"""문제 설명 속 그림을 모델 입력으로 바꾸는 공통 함수"""
import base64
import io
import logging
import os
import re
from html import unescape
from urllib.parse import unquote, urlsplit

from django.conf import settings
from PIL import Image

logger = logging.getLogger(__name__)

# 한 문제에서 보낼 최대 그림 수
MAX_IMAGES = 5
# 긴 변 최대 픽셀, 1024x1024 그림 한 장이 약 1024 토큰
MAX_IMAGE_SIDE = 1024
UNAVAILABLE_IMAGE_MARK = "[볼 수 없는 그림]"

_IMG_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_SRC_ATTR = re.compile(r"""\ssrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.IGNORECASE)


def _get_upload_path(img_tag):
    """업로드 폴더에 있는 그림의 파일 경로, 외부 주소의 그림은 None"""
    match = _SRC_ATTR.search(img_tag)
    if not match:
        return None
    src = unescape(next(group for group in match.groups() if group is not None)).strip()
    folder, name = os.path.split(unquote(urlsplit(src).path))
    if folder != settings.UPLOAD_PREFIX or not name:
        return None
    return os.path.join(settings.UPLOAD_DIR, name)


def _load_as_data_url(path):
    with Image.open(path) as image:
        rgba = image.convert("RGBA")
    rgba.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    # 투명 배경은 화면처럼 흰색으로 채움
    canvas = Image.new("RGB", rgba.size, "white")
    canvas.paste(rgba, mask=rgba.getchannel("A"))
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def mark_images(html, images):
    """그림 태그를 [그림 N] 글자로 바꾸고, 읽은 그림은 images 에 순서대로 추가"""
    def replace(match):
        if len(images) >= MAX_IMAGES:
            return UNAVAILABLE_IMAGE_MARK
        try:
            path = _get_upload_path(match.group(0))
            if path is None:
                return UNAVAILABLE_IMAGE_MARK
            images.append(_load_as_data_url(path))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            # 그림을 못 읽어도 글만으로 답변
            logger.warning("Failed to load problem image: %s", exc)
            return UNAVAILABLE_IMAGE_MARK
        return f"[그림 {len(images)}]"

    return _IMG_TAG.sub(replace, html or "")


def build_problem_content(prompt, images):
    """문제 글 뒤에 그림을 붙인 메시지 내용, 그림이 없으면 글 그대로"""
    if not images:
        return prompt

    content = [{
        "type": "text",
        "text": (
            f"{prompt}\n\n"
            "The images of the problem follow. [그림 N] in the problem text marks where image N appears.\n"
            "The student already sees them on the problem page, and you cannot send images. "
            "If asked to show one, say it is on the problem page and describe it in words. "
            "Never write `![...](...)` or an image URL."
        ),
    }]
    for number, url in enumerate(images, start=1):
        content.append({"type": "text", "text": f"[그림 {number}]"})
        content.append({"type": "image_url", "image_url": {"url": url}})
    return content
