"""本机 FFmpeg 合成，临时素材仅进入配置的私有目录，失败删除临时文件。"""

import io
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

from app.creative_contract import CreativeError


def compose(references, values):
    import imageio_ffmpeg

    root = os.getenv("QA_CORE_PRIVATE_ROOT", "")
    testing = os.getenv("QA_CORE_TESTING") == "true"
    if not root and not testing:
        raise CreativeError("本机合成需要配置仓库外的私有存储目录。", 503)
    parent = Path(root) / "creative-tmp" if root else None
    if parent:
        repo = Path(__file__).resolve().parents[2]
        if parent.resolve().is_relative_to(repo):
            raise CreativeError("合成临时目录必须在仓库外。", 503)
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not references:
        raise CreativeError("合成需要选定素材。")
    size = {"1:1": (720, 720), "9:16": (540, 960), "16:9": (960, 540)}[values["ratio"]]
    with tempfile.TemporaryDirectory(prefix="creative-render-", dir=parent) as directory:
        path = Path(directory)
        output = path / "output.mp4"
        if references[0][0].startswith("video/"):
            source = path / "input.video"
            source.write_bytes(references[0][1])
            command = [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(source),
                "-t",
                str(values["duration"]),
                "-vf",
                f"scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease,pad={size[0]}:{size[1]}:(ow-iw)/2:(oh-ih)/2",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(output),
            ]
            try:
                result = subprocess.run(command, capture_output=True, timeout=90, check=False)
                if result.returncode:
                    raise CreativeError("视频无法合成，请检查编码格式。")
            except subprocess.TimeoutExpired:
                raise CreativeError("本机合成超过等待时间。", 503) from None
        else:
            images = []
            for mime, content in references:
                if mime == "image/svg+xml":
                    raise CreativeError("本机实拍拼接请上传 PNG／JPG 图片，演示 SVG 无法拼接。")
                with Image.open(io.BytesIO(content)) as original:
                    images.append(
                        ImageOps.fit(ImageOps.exif_transpose(original).convert("RGB"), size)
                    )
            writer = imageio_ffmpeg.write_frames(
                str(output),
                size,
                fps=24,
                codec="libx264",
                quality=6,
                output_params=["-preset", "veryfast", "-movflags", "+faststart"],
            )
            try:
                writer.send(None)
                frames = values["duration"] * 24
                for index in range(frames):
                    position = index * len(images) / frames
                    current = min(int(position), len(images) - 1)
                    fraction = position - current
                    frame = images[current]
                    if fraction > 0.8 and current + 1 < len(images):
                        frame = Image.blend(frame, images[current + 1], (fraction - 0.8) * 5)
                    writer.send(frame.tobytes())
            finally:
                writer.close()
        if not output.exists() or output.stat().st_size > 25 * 1024 * 1024:
            raise CreativeError("合成结果为空或超过容量上限。")
        return output.read_bytes()
