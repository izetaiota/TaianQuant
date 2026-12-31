"""
语音转写服务 — 视频 → 音频 → 文字

Level 1: 仅提取视频 desc 文案 (零成本)
Level 2: ffmpeg 提取音频 → faster-whisper 本地 ASR

依赖:
  pip install faster-whisper
  需要系统安装 ffmpeg
"""
import logging
import asyncio
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


async def extract_audio(video_path: Path) -> Path | None:
    """从视频中提取音频 (mp3)"""
    audio_path = video_path.with_suffix(".mp3")
    if audio_path.exists():
        return audio_path

    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vn", "-acodec", "libmp3lame", "-ar", "16000", "-ac", "1",
        str(audio_path),
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()
        if proc.returncode != 0:
            logger.error("ffmpeg 失败: %s", stderr.decode(errors="ignore")[-500:])
            return None
        logger.info("音频提取完成: %s", audio_path)
        return audio_path
    except FileNotFoundError:
        logger.error("ffmpeg 未安装，请先安装 ffmpeg")
        return None


# ---------- faster-whisper 本地 ASR ---------- #

_model = None
_model_lock = asyncio.Lock()


async def _get_whisper_model():
    """懒加载 whisper 模型 (仅首次调用时加载)"""
    global _model
    if _model is not None:
        return _model

    async with _model_lock:
        if _model is not None:
            return _model
        try:
            from faster_whisper import WhisperModel
            logger.info("正在加载 faster-whisper 模型 (base)...")
            # 首次使用 base 模型，平衡速度和准确率
            # 可改为 large-v3 以获得更高准确率 (需 ~3GB 显存)
            _model = WhisperModel("base", device="cpu", compute_type="int8")
            logger.info("faster-whisper 模型加载完成")
            return _model
        except ImportError:
            logger.error("faster-whisper 未安装: pip install faster-whisper")
            return None
        except Exception as e:
            logger.error("faster-whisper 加载失败: %s", e)
            return None


async def transcribe_audio(audio_path: Path) -> str | None:
    """使用 faster-whisper 将音频转为文字"""
    model = await _get_whisper_model()
    if model is None:
        return None

    def _run():
        segments, info = model.transcribe(
            str(audio_path),
            language="zh",
            beam_size=5,
            vad_filter=True,
        )
        text_parts = []
        for seg in segments:
            text_parts.append(seg.text.strip())
        return "\n".join(text_parts)

    try:
        result = await asyncio.to_thread(_run)
        logger.info("转写完成: %d 字符", len(result))
        return result
    except Exception as e:
        logger.error("转写失败 [%s]: %s", audio_path, e)
        return None


async def transcribe_video(video_path: Path) -> str | None:
    """完整流程: 视频 → 音频 → 文字"""
    audio = await extract_audio(video_path)
    if audio is None:
        return None
    return await transcribe_audio(audio)
