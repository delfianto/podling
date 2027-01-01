"""Supported gallery/image hoster adapters ported from clanker-media-dl."""

from __future__ import annotations

from dataset_core.paths import DatasetPrepError

from .base import Hoster
from .bunkr import BunkrHoster
from .civitai import CivitaiHoster
from .erome import EromeHoster
from .girlsreleased import GirlsReleasedHoster
from .imagebam import ImageBamHoster
from .imgbb import ImgBBHoster
from .imgbox import ImgBoxHoster
from .jpg6 import JPG6Hoster
from .leaf import LeafHoster

HOSTERS: tuple[Hoster, ...] = (
    ImageBamHoster(),
    ImgBoxHoster(),
    ImgBBHoster(),
    JPG6Hoster(),
    EromeHoster(),
    BunkrHoster(),
    GirlsReleasedHoster(),
    CivitaiHoster(),
    LeafHoster(),
)


def get_hoster(url: str) -> Hoster:
    for hoster in HOSTERS:
        if hoster.matches(url):
            return hoster
    raise DatasetPrepError(f"No hoster adapter for URL: {url}")


__all__ = [
    "HOSTERS",
    "BunkrHoster",
    "CivitaiHoster",
    "EromeHoster",
    "GirlsReleasedHoster",
    "Hoster",
    "ImageBamHoster",
    "ImgBBHoster",
    "ImgBoxHoster",
    "JPG6Hoster",
    "LeafHoster",
    "get_hoster",
]
