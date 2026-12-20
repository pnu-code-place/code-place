import os
from django.conf import settings
from account.serializers import FileUploadForm
from profile.serializers import ImageUploadForm
from utils.shortcuts import rand_str
from utils.api import CSRFExemptAPIView
import logging

logger = logging.getLogger(__name__)

# 업로드 파일은 사이트와 같은 도메인에서 서비스되므로 브라우저가 문서나 스크립트로 실행할 수 있는 형식은 받지 않는다

class SimditorImageUploadAPIView(CSRFExemptAPIView):
    request_parsers = ()

    def post(self, request):
        form = ImageUploadForm(request.POST, request.FILES)
        if form.is_valid():
            img = form.cleaned_data["image"]
        else:
            return self.response({"success": False, "msg": "Upload failed", "file_path": ""})

        suffix = os.path.splitext(img.name)[-1].lower()
        if suffix not in [".gif", ".jpg", ".jpeg", ".bmp", ".png"]:
            return self.response({"success": False, "msg": "Unsupported file format", "file_path": ""})
        img_name = rand_str(10) + suffix
        try:
            with open(os.path.join(settings.UPLOAD_DIR, img_name), "wb") as imgFile:
                for chunk in img:
                    imgFile.write(chunk)
        except IOError as e:
            logger.error(e)
            return self.response({"success": False, "msg": "Upload Error", "file_path": ""})
        return self.response({"success": True, "msg": "Success", "file_path": f"{settings.UPLOAD_PREFIX}/{img_name}"})


# /public/upload는 사이트와 같은 주소에서 열리므로 브라우저가 스크립트로 실행하는 형식은 받지 않는다
BLOCKED_FILE_SUFFIXES = {
    ".html", ".htm", ".xhtml", ".shtml", ".mht", ".mhtml", ".svg", ".svgz",
    ".xml", ".xsl", ".xslt", ".js", ".mjs", ".swf", ".hta",
}


class SimditorFileUploadAPIView(CSRFExemptAPIView):
    request_parsers = ()

    def post(self, request):
        form = FileUploadForm(request.POST, request.FILES)
        if form.is_valid():
            file = form.cleaned_data["file"]
        else:
            return self.response({"success": False, "msg": "Upload failed"})

        suffix = os.path.splitext(file.name)[-1].lower()
        if suffix in BLOCKED_FILE_SUFFIXES:
            return self.response({"success": False, "msg": "Unsupported file format"})
        file_name = rand_str(10) + suffix
        try:
            with open(os.path.join(settings.UPLOAD_DIR, file_name), "wb") as f:
                for chunk in file:
                    f.write(chunk)
        except IOError as e:
            logger.error(e)
            return self.response({"success": False, "msg": "Upload Error"})
        return self.response({
            "success": True,
            "msg": "Success",
            "file_path": f"{settings.UPLOAD_PREFIX}/{file_name}",
            "file_name": file.name
        })
