import unittest
from types import SimpleNamespace
from media_toolkit.quality_metadata import choose_equal

class Rank(unittest.TestCase):
 def test_stream_bitrate_fractional_fps(self):
  for low,high in ((1793000,5006000),(13710000,14144000)):
   a,b=SimpleNamespace(),SimpleNamespace()
   data=lambda bitrate,fps,d:dict(video=dict(codec_name='h264',width=1920,height=1080),fps=fps,duration=d,bitrate=bitrate)
   m={id(a):data(low,30.0001,4398.1),id(b):data(high,30,4398)}
   if high/low>1.05:self.assertIs(choose_equal([a,b],m),b)
   else:self.assertIn(choose_equal([a,b],m),(a,b))

