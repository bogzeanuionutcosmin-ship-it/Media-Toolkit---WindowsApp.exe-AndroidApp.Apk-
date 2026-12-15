from pathlib import Path
import random
import shutil
import sqlite3
import tempfile
import unittest

from media_toolkit.duplicate_plan import (candidate_hints, compare_candidate,
    full_duplicates, strong_match)
from media_toolkit.visual_transforms import (sample, transform_rgb, sequence, paired_keys,
    plain_keys, variants, ORIENTATIONS, RGB_BYTES, masked_corner_keys, corner_pixels)
from media_toolkit.visual_transforms import tile_luminance
from media_toolkit.similarity import signature
from media_toolkit.engine import ffmpeg
from media_toolkit.files import Journal
from test_core import context


def fingerprint(seed):
    rng=random.Random(seed)
    return sample(0.,bytes(rng.randrange(256) for _ in range(RGB_BYTES)))


class TransformRules(unittest.TestCase):
    def test_tile_luminance_exact_reference(self):
        rng=random.Random(92173)
        frames=[bytes([v])*RGB_BYTES for v in (0,1,127,254,255)]
        frames.extend(rng.randbytes(RGB_BYTES) for _ in range(64))
        for rgb in frames:
            expected=[]
            for y in range(9):
                for x in range(9):
                    value=0
                    for dy in range(3):
                        for dx in range(3):
                            j=((y*3+dy)*27+x*3+dx)*3
                            value+=77*rgb[j]+150*rgb[j+1]+29*rgb[j+2]
                    expected.append(value//2304)
            self.assertEqual(tile_luminance(rgb),expected)
            sig=signature(expected)
            self.assertEqual(sample(1.25,rgb),(1.25,*sig,rgb) if sig is not None else None)

    def test_orientation_inverse_and_color_negative(self):
        src=fingerprint(721)
        for name,inverse in [('rotate-90','rotate-270'),('flip-h','flip-h'),('transpose','transpose'),
                             ('flip-v','flip-v'),('transverse','transverse'),('rotate-180','rotate-180')]:
            self.assertEqual(transform_rgb(transform_rgb(src[4],name),inverse),src[4])
        alt=variants([src],'Strict',context())
        for name in ORIENTATIONS:
            right=alt[name]
            self.assertTrue(strong_match(sequence(right, {'rotate-90':'rotate-270','rotate-270':'rotate-90'}.get(name,name)),
                                         [src],'photo','Strict'))
        unrelated=fingerprint(852)
        self.assertIsNone(compare_candidate([src],[unrelated],alt,
            {('plain','plain'),*(('left',name) for name in alt)},'photo','Strict',context()))

    def test_temporal_coverage_four_absolute_anchors_enough_for_trim(self):
        # Eleven samples in the shorter clip, but only four absolute anchors
        # align exactly. Their span covers most of the shorter clip.
        short_times=[0.,.28,.85,1.,1.43,2.,2.28,2.85,3.,3.14,3.71]
        short=[(t,*fingerprint(i+101)[1:]) for i,t in enumerate(short_times)]
        anchors={1.+row[0]:row[1:] for row in short if row[0].is_integer()}
        long_times=[0.,.5,1.,1.5,2.,2.5,3.,3.5,4.,4.5,5.,5.5,6.,6.5]
        long=[(t,*anchors[t]) if t in anchors else (t,*fingerprint(i+501)[1:]) for i,t in enumerate(long_times)]
        self.assertTrue(strong_match(long,short,'video','Medie'))
        # Four frames concentrated in a tiny interval must not qualify.
        concentrated=[(i*.1,*fingerprint(i+701)[1:]) for i in range(4)]
        left=concentrated+[(float(i),*fingerprint(i+801)[1:]) for i in range(1,7)]
        right=concentrated+[(float(i),*fingerprint(i+901)[1:]) for i in range(1,7)]
        self.assertFalse(strong_match(left,right,'video','Medie'))

    def test_large_index_does_not_promote_single_band_collisions(self):
        db=sqlite3.connect(':memory:')
        db.executescript('''CREATE TABLE bands(band INTEGER,value INTEGER,item INTEGER,
            PRIMARY KEY(band,value,item)) WITHOUT ROWID;
            CREATE TABLE transform_bands(variant TEXT,band INTEGER,value INTEGER,item INTEGER,
            PRIMARY KEY(variant,band,value,item)) WITHOUT ROWID;''')
        sig=[fingerprint(4)];band,value=next(iter(plain_keys(sig)))
        db.executemany('INSERT INTO bands VALUES(?,?,?)',((band,value,i) for i in range(1,1001)))
        db.executemany('INSERT INTO transform_bands VALUES(?,?,?,?)',
            (('plain',band,value,2000) for band,value in paired_keys(sig)))
        hints,saturated=candidate_hints(db,sig,{},context(),dense=True)
        self.assertFalse(saturated);self.assertEqual(hints,{2000:{('plain','plain')}})
        self.assertEqual(candidate_hints(db,sig,{},context()),({},True))
        db.executemany('INSERT INTO transform_bands VALUES(?,?,?,?)',
            (('plain',band,value,i) for band,value in paired_keys(sig) for i in range(1,130)))
        self.assertEqual(candidate_hints(db,sig,{},context(),dense=True),({},True))
        db.close()

    def test_masked_corner_discovery_is_review_only(self):
        original=fingerprint(39)
        self.assertIsNotNone(original)
        rgb=bytearray(original[4])
        for i in corner_pixels('top-left'):
            rgb[i:i+3]=b'\xff\xff\xff'
        altered=sample(0.,bytes(rgb))
        self.assertIsNotNone(altered)
        key='review-corner-top-left'
        left=masked_corner_keys([original],'Medie',context())
        right=masked_corner_keys([altered],'Medie',context())
        self.assertTrue(left[key]);self.assertEqual(left[key],right[key])
        self.assertEqual(masked_corner_keys([original],'Rapid',context()),{})
        db=sqlite3.connect(':memory:')
        try:
            db.executescript('''CREATE TABLE bands(band INTEGER,value INTEGER,item INTEGER);
                CREATE TABLE transform_bands(variant TEXT,band INTEGER,value INTEGER,item INTEGER,
                PRIMARY KEY(variant,band,value,item)) WITHOUT ROWID;''')
            db.executemany('INSERT INTO transform_bands VALUES(?,?,?,?)',
                           ((key,band,value,1) for band,value in left[key]))
            hints,saturated=candidate_hints(db,[altered],{},context(),dense=True,review_keys=right)
            self.assertFalse(saturated)
            self.assertEqual(hints,{1:{('review',key)}})
            self.assertEqual(compare_candidate([altered],[original],{},hints[1],'photo','Medie',context()),
                             (0,'review:corner-top-left'))
            # Even identical full fingerprints cannot be promoted on a
            # masked-only retrieval hint.
            self.assertEqual(compare_candidate([original],[original],{},hints[1],'photo','Medie',context())[0],0)
        finally:db.close()

    def test_masked_review_still_checks_unmasked_content(self):
        original=fingerprint(39)
        rgb=bytearray(original[4])
        # Preserve the masked corner but change everything else.
        keep=set(corner_pixels('top-left'))
        for i in range(0,RGB_BYTES,3):
            if i not in keep:
                rgb[i:i+3]=bytes(255-v for v in rgb[i:i+3])
        altered=sample(0.,bytes(rgb))
        self.assertIsNotNone(altered)
        self.assertIsNone(compare_candidate([original],[altered],{},
            {('review','review-corner-top-left')},'photo','Strict',context()))

    def test_crop_discovery_in_both_source_orders(self):
        db=sqlite3.connect(':memory:')
        db.executescript('''CREATE TABLE bands(band INTEGER,value INTEGER,item INTEGER);
            CREATE TABLE transform_bands(variant TEXT,band INTEGER,value INTEGER,item INTEGER,
            PRIMARY KEY(variant,band,value,item)) WITHOUT ROWID;''')
        original=[fingerprint(39)];cropped=sequence(original,'crop-3')
        db.executemany('INSERT INTO transform_bands VALUES(?,?,?,?)',
            (('plain',band,value,1) for band,value in paired_keys(cropped)))
        hints,saturated=candidate_hints(db,original,variants(original,'Rapid',context()),context(),dense=True)
        self.assertFalse(saturated);self.assertIn(('left','crop-3'),hints[1])
        db.execute('DELETE FROM transform_bands')
        db.executemany('INSERT INTO transform_bands VALUES(?,?,?,?)',
            (('crop-3',band,value,1) for band,value in paired_keys(cropped)))
        hints,saturated=candidate_hints(db,cropped,variants(cropped,'Rapid',context()),context(),dense=True)
        self.assertFalse(saturated);self.assertIn(('right','crop-3'),hints[1])
        db.close()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
class TransformedMedia(unittest.TestCase):
    def pair(self,filt,level='Medie',kind='photo',expected='strong',evidence=None):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=Path(tmp)/'state'
            a=root/('original.png' if kind=='photo' else 'original.mp4')
            b=root/('altered.png' if kind=='photo' else 'altered.mp4')
            options=['-frames:v','1'] if kind=='photo' else ['-t','7','-c:v','libx264','-threads','1']
            ffmpeg(['-f','lavfi','-i','testsrc2=size=216x216:rate=20',*options,a],context())
            ffmpeg(['-i',a,'-vf',filt,*options,b],context())
            original={a.name:a.read_bytes(),b.name:b.read_bytes()}
            result=full_duplicates(root,state,kind,level,False,context())
            db=sqlite3.connect(next(state.glob('duplicate-plan-*.sqlite3')))
            try:edges=db.execute('SELECT strong,evidence FROM candidates').fetchall()
            finally:db.close()
            if expected=='strong':
                self.assertIn('probabile: 2',result,(filt,edges))
                self.assertEqual(len(edges),1);self.assertEqual(edges[0][0],1)
                if evidence:self.assertIn(evidence,edges[0][1])
                with Journal(state/'journal.sqlite3') as journal:
                    journal.undo(context());journal.undo(context())
                self.assertEqual({a.name:a.read_bytes(),b.name:b.read_bytes()},original)
            else:
                self.assertIn('nemodificate/neconfirmate: 2',result,(filt,edges))
                self.assertEqual(len(edges),1);self.assertEqual(edges[0][0],0)
                if evidence:self.assertIn(evidence,edges[0][1])
                self.assertEqual({a.name:a.read_bytes(),b.name:b.read_bytes()},original)
    def test_full_report_dry_run_never_moves_even_empty_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();state=Path(tmp)/'state'
            a=root/'one.png';b=root/'two.png';empty=root/'empty.png'
            ffmpeg(['-f','lavfi','-i','testsrc2=size=128x96:rate=1','-frames:v','1',a],context())
            shutil.copyfile(a,b);empty.touch()
            result=full_duplicates(root,state,'photo','Rapid',False,context(),apply=False)
            self.assertIn('fără mutări',result);self.assertIn('Exacte: 2',result)
            self.assertEqual(set(root.iterdir()),{a,b,empty})
            self.assertFalse((state/'journal.sqlite3').exists())
            db=sqlite3.connect(next(state.glob('duplicate-plan-*.sqlite3')))
            try:
                self.assertEqual(db.execute("SELECT value FROM run WHERE key='status'").fetchone()[0],'ready')
                self.assertEqual(db.execute("SELECT COUNT(*) FROM moves WHERE status='planned'").fetchone()[0],3)
            finally:db.close()

    def test_mirrored_photo_rapid(self):
        self.pair('hflip','Rapid',evidence='flip-h')
    def test_rotated_photo_medium(self):
        self.pair('transpose=1',evidence='rotate-')
    def test_cropped_photo_strict(self):
        self.pair('crop=168:168:24:24','Strict',evidence='crop-3')
    def test_corner_overlay_retained_for_review(self):
        self.pair('drawbox=x=0:y=0:w=48:h=48:color=white:t=fill',
                  expected='weak',evidence='corner-top-left')
    def test_brightness_change_retained_for_review(self):
        self.pair('eq=brightness=0.07',expected='weak')
    def test_mirrored_reencoded_video_different_duration(self):
        # trim via filter, reset timestamps, keep common motion sequence
        self.pair('trim=start=1:end=5,setpts=PTS-STARTPTS,hflip,scale=160:160',
                  kind='video',evidence='flip-h')
    def test_rotated_video(self):
        self.pair('transpose=1',kind='video',evidence='rotate-')
