"""Synthetic CPU-only neural experiment; never loads or saves user media or models."""
import argparse
import json
import math
from time import perf_counter


def run(steps=80, threads=2):
    if not 1 <= steps <= 200 or not 1 <= threads <= 4:
        raise ValueError('Experiment bounds exceeded')
    import torch
    from torch import nn
    from torch.nn import functional as F

    torch.set_num_threads(threads)
    torch.manual_seed(20261213)
    device = torch.device('cpu')
    torch.use_deterministic_algorithms(True)

    def fixtures(seed, count):
        g = torch.Generator(device=device).manual_seed(seed)
        axis = torch.linspace(0, 1, 64, device=device)
        y, x = torch.meshgrid(axis, axis, indexing='ij')
        result = []
        for _ in range(count):
            c = torch.rand((3, 5), generator=g, device=device)
            planes = []
            for k in range(3):
                wave = .22 * torch.sin((x * (2+c[k,0]*8) + y * (2+c[k,1]*8)) * math.pi + c[k,2]*6)
                edge = .27 * ((x + y*c[k,3]) > (.35+c[k,4]*.6)).float()
                planes.append((.3 + wave + edge + .15*y).clamp(0,1))
            result.append(torch.stack(planes))
        return torch.stack(result)

    train = fixtures(7, 24)
    holdout = fixtures(29, 8)
    model = nn.Sequential(nn.Conv2d(3, 16, 5, padding=2), nn.ReLU(),
                          nn.Conv2d(16, 16, 3, padding=1), nn.ReLU(),
                          nn.Conv2d(16, 12, 3, padding=1), nn.PixelShuffle(2)).to(device)
    # Learn a residual; bicubic is the initial reference, not a second model.
    nn.init.zeros_(model[4].weight)
    nn.init.zeros_(model[4].bias)
    optimizer = torch.optim.Adam(model.parameters(), lr=.001)

    def reduce(x):
        return F.avg_pool2d(x,2)

    def base(x):
        return F.interpolate(x,scale_factor=2,mode='bicubic',align_corners=False).clamp(0,1)

    start = perf_counter()
    model.train()
    for i in range(steps):
        target = train[(i*4)%24:(i*4)%24+4]
        low = reduce(target)
        out = base(low) + model(low)
        loss = F.mse_loss(out,target)
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
    training_seconds = perf_counter()-start
    model.eval()
    with torch.inference_mode():
        low = reduce(holdout)
        start = perf_counter()
        baseline = base(low)
        base_seconds = perf_counter()-start
        start = perf_counter()
        neural = (base(low)+model(low)).clamp(0,1)
        neural_seconds = perf_counter()-start
        if neural.shape != holdout.shape or not torch.isfinite(neural).all():
            raise RuntimeError('Invalid output')
        def scores(result):
            mse = (result-holdout).square().mean(dim=(1,2,3))
            return [None if m == 0 else round(-10*math.log10(m),4) for m in mse.tolist()]
        b, n = scores(baseline), scores(neural)
    return {'scope':'synthetic CPU experiment only','torch':torch.__version__,
            'device':'cpu','threads':threads,'steps':steps,'parameters':sum(p.numel() for p in model.parameters()),
            'train_images':24,'holdout_images':8,'resolution':'32x32 to 64x64',
            'train_seconds':round(training_seconds,4),'bicubic_seconds':round(base_seconds,6),
            'neural_seconds':round(neural_seconds,6),'bicubic_psnr_db':b,'neural_psnr_db':n,
            'mean_bicubic_psnr_db':round(sum(b)/len(b),4) if None not in b else None,
            'mean_neural_psnr_db':round(sum(n)/len(n),4) if None not in n else None,
            'model_saved':False,'production_enabled':False,'network_isolation_verified':False}


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--steps',type=int,choices=range(1,201),default=80)
    p.add_argument('--threads',type=int,choices=range(1,5),default=2)
    args=p.parse_args()
    print(json.dumps(run(args.steps,args.threads),indent=2,allow_nan=False))
