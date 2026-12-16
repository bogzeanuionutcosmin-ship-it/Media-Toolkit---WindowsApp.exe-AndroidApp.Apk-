import unittest
from unittest.mock import patch

from tools.batch_sampling_experiment import batched, RGB_BYTES


class BatchExperiment(unittest.TestCase):
    def test_bounds_checked_before_decode(self):
        for times in ([],[0.],[0.]*31,[0.,9.],[0.,float('nan')],[-1.,0.]):
            with patch('tools.batch_sampling_experiment.ffmpeg') as ff:
                with self.assertRaises(ValueError):batched('not-opened.mp4',times)
                ff.assert_not_called()

    def test_batched_frame_order_and_count(self):
        raw=b'a'*RGB_BYTES+b'b'*RGB_BYTES
        with patch('tools.batch_sampling_experiment.ffmpeg',return_value=raw) as ff:
            result=batched('fixture.mp4',[0.,1.25])
        self.assertEqual(result,[b'a'*RGB_BYTES,b'b'*RGB_BYTES])
        args=ff.call_args.args[0]
        self.assertEqual(args[args.index('-frames:v')+1],'2')
        graph=args[args.index('-filter_complex')+1]
        self.assertIn('trim=start=1.25000,trim=end_frame=1',graph)
        self.assertIn('[v0][v1]concat=n=2:v=1:a=0[out]',graph)
