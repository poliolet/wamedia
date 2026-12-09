"""Bounded format recognition using invented headers, never personal media."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'preview'))
from core import MEDIA_HEADER_LIMIT, media_kind


def ftyp(major,compatible=(),extended=False):
    body=major+bytes(4)+b''.join(compatible)
    return ((1).to_bytes(4,'big')+b'ftyp'+(len(body)+16).to_bytes(8,'big')+body
            if extended else (len(body)+8).to_bytes(4,'big')+b'ftyp'+body)


class MediaDetectionTests(unittest.TestCase):
    def test_unknown_major_with_explicit_mp4_compatibility(self):
        for extended in (False,True):
            with self.subTest(extended=extended):
                self.assertEqual(media_kind(ftyp(b'X001',(b'isom',b'X002',b'mp42'),extended)), 'mp4')
        # Supported compatibility may be beyond the former 32-byte prefix.
        data=ftyp(b'X001',(b'X002',)*20+(b'mp41',))
        self.assertGreater(len(data),32);self.assertEqual(media_kind(data),'mp4')
        self.assertIsNone(media_kind(data[:32]))

    def test_existing_formats_and_image_base_compatibility(self):
        for major,kind in [(b'isom','mp4'),(b'iso2','mp4'),(b'mp42','mp4'),(b'avc1','mp4'),
                           (b'M4V ','mp4'),(b'qt  ','mov'),(b'heic','heic'),(b'mif1','heic'),(b'avif','avif')]:
            with self.subTest(major=major):self.assertEqual(media_kind(ftyp(major)),kind)
        self.assertEqual(media_kind(ftyp(b'avif',(b'mif1',b'isom'))),'avif')
        self.assertEqual(media_kind(ftyp(b'heic',(b'mif1',b'isom'))),'heic')
        for data,kind in [(b'\x89PNG\r\n\x1a\n','png'),(b'\xff\xd8\xff','jpg'),(b'GIF89a','gif'),(b'RIFF'+bytes(4)+b'WEBP','webp')]:
            self.assertEqual(media_kind(data),kind)

    def test_truncation_lengths_and_bounded_brand_list(self):
        valid=ftyp(b'X001',(b'isom',b'mp42'))
        for end in range(len(valid)):
            with self.subTest(end=end):self.assertIsNone(media_kind(valid[:end]))
        for size in (0,2,8,12,15,17,len(valid)+4,2**32-1):
            with self.subTest(size=size):self.assertIsNone(media_kind(size.to_bytes(4,'big')+valid[4:]))
        for size in (0,8,16,23,25,2**64-1):
            self.assertIsNone(media_kind((1).to_bytes(4,'big')+b'ftyp'+size.to_bytes(8,'big')+valid[8:]))
        limit=ftyp(b'X001',(b'X002',)*((MEDIA_HEADER_LIMIT-20)//4)+(b'mp42',))
        self.assertEqual(len(limit),MEDIA_HEADER_LIMIT);self.assertEqual(media_kind(limit),'mp4')
        beyond=(len(limit)+4).to_bytes(4,'big')+limit[4:]+b'mp42'
        self.assertIsNone(media_kind(beyond))

    def test_no_payload_search_generic_fallback_or_conflicting_families(self):
        self.assertIsNone(media_kind(ftyp(b'X001',(b'isom',))+b'mp42'))
        self.assertIsNone(media_kind(ftyp(b'X001',(b'X002',))))
        self.assertIsNone(media_kind(b'padding!'+ftyp(b'mp42')))
        self.assertIsNone(media_kind((16).to_bytes(4,'big')+b'ftypX001mp42')) # minor version is not a brand
        for major,compatible in [(b'heic',(b'mp42',)),(b'avif',(b'mp42',)),(b'qt  ',(b'mp42',)),
                                 (b'X001',(b'mif1',b'mp42')),(b'heic',(b'avif',)),
                                 (b'M4A ',(b'mp42',)),(b'mp42',(b'M4B ',))]:
            with self.subTest(major=major,compatible=compatible):
                self.assertIsNone(media_kind(ftyp(major,compatible)))


if __name__=='__main__':unittest.main()
