"""
Pronunciation scoring service — ASR-based, không phụ thuộc cloud API.

Defense angle (Chương 4): so với Azure Speech / Speechace (paid, cloud, privacy
issues) hoặc wav2vec2 phoneme-level (~300MB+ extra model + setup phức tạp),
hệ thống này dùng CHÍNH Whisper STT đã có để chấm điểm phát âm:

  1. Nhận audio user đọc + reference_text user MUỐN đọc
  2. Whisper transcribe audio → got_text
  3. So sánh got_text vs reference_text:
     - Word-level alignment bằng difflib.SequenceMatcher
     - Đánh dấu từng từ: matched / wrong / missing / extra
     - Score tổng = matched_words / max(ref_words, got_words)
  4. Trả về feedback chi tiết: chữ nào đọc sai

Trade-off (cần nêu trong báo cáo):
- ƯU: cost=0, privacy-friendly (local), reuse infrastructure sẵn có
- NHƯỢC: không phân tích cấp phoneme; chỉ "đúng/sai từ" chứ không "đúng X%
  âm 'th'". Phù hợp luyện phát âm câu hoàn chỉnh, không phù hợp luyện từng
  âm tiết riêng lẻ.
"""
import json
import logging
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Literal, Optional

logger = logging.getLogger(__name__)


# ==========================================================
# Word alignment data classes
# ==========================================================
WordStatus = Literal["match", "wrong", "missing", "extra"]


@dataclass
class WordResult:
    """Kết quả align 1 từ giữa reference và transcription."""
    ref: Optional[str]      # từ trong reference (None nếu đây là từ "extra" user thêm vào)
    got: Optional[str]      # từ user thực đọc (None nếu user "missing" từ ref)
    status: WordStatus      # match / wrong / missing / extra


@dataclass
class PronunciationScore:
    score: float            # 0.0 - 1.0
    transcription: str      # text Whisper nghe được (đã normalize)
    reference: str          # text mục tiêu (đã normalize)
    words: list[WordResult] # alignment chi tiết
    wrong_words: list[str]  # ref words user đọc sai / thiếu (dễ hiển thị)


# ==========================================================
# Helpers
# ==========================================================
def _normalize_for_compare(text: str) -> str:
    """
    Chuẩn hóa text để so khớp:
    - Lowercase
    - Bỏ dấu câu (giữ chữ + số + space)
    - Trim + collapse whitespace
    KHÔNG strip dấu tiếng Việt — phát âm "đứa" vs "dua" khác nhau, cần phân biệt.
    """
    t = text.lower()
    # Bỏ dấu câu nhưng giữ chữ Unicode (tiếng Việt, tiếng Nhật...)
    t = re.sub(r"[^\w\s]", " ", t, flags=re.UNICODE)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _tokenize(text: str) -> list[str]:
    """Tách thành list từ. Đơn vị từ ở đây là token whitespace-separated."""
    return text.split() if text else []


# ==========================================================
# Core scoring
# ==========================================================
def score_pronunciation(
    reference_text: str,
    transcription: str,
) -> PronunciationScore:
    """
    Chấm phát âm dựa trên alignment giữa reference (text gốc) và transcription
    (Whisper trả về).

    Score = matched_words / max(len(ref), len(got)).
    Dùng max thay vì len(ref) để penalize cả 2 lỗi:
    - "Missing" (user bỏ qua từ): tử số giảm
    - "Extra" (user thêm từ): mẫu số tăng

    Threshold gợi ý cho UI:
    - >= 0.85: Tốt (xanh)
    - 0.60-0.85: Khá (vàng)
    - < 0.60: Cần luyện thêm (đỏ)
    """
    ref_norm = _normalize_for_compare(reference_text)
    got_norm = _normalize_for_compare(transcription)
    ref_words = _tokenize(ref_norm)
    got_words = _tokenize(got_norm)

    if not ref_words:
        return PronunciationScore(
            score=0.0,
            transcription=got_norm,
            reference=ref_norm,
            words=[],
            wrong_words=[],
        )
    if not got_words:
        # User không đọc gì cả → tất cả ref đều missing
        return PronunciationScore(
            score=0.0,
            transcription="",
            reference=ref_norm,
            words=[WordResult(ref=w, got=None, status="missing") for w in ref_words],
            wrong_words=list(ref_words),
        )

    # SequenceMatcher align 2 list từ
    matcher = SequenceMatcher(a=ref_words, b=got_words, autojunk=False)
    results: list[WordResult] = []
    matched_count = 0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                results.append(WordResult(ref=ref_words[i1 + k], got=got_words[j1 + k], status="match"))
                matched_count += 1
        elif tag == "replace":
            # Cùng vị trí nhưng từ khác → 'wrong'. Nếu số lượng khác nhau:
            # phần dư bên ref → 'missing', phần dư bên got → 'extra'.
            n = min(i2 - i1, j2 - j1)
            for k in range(n):
                results.append(WordResult(ref=ref_words[i1 + k], got=got_words[j1 + k], status="wrong"))
            if (i2 - i1) > n:
                for k in range(n, i2 - i1):
                    results.append(WordResult(ref=ref_words[i1 + k], got=None, status="missing"))
            if (j2 - j1) > n:
                for k in range(n, j2 - j1):
                    results.append(WordResult(ref=None, got=got_words[j1 + k], status="extra"))
        elif tag == "delete":
            for k in range(i2 - i1):
                results.append(WordResult(ref=ref_words[i1 + k], got=None, status="missing"))
        elif tag == "insert":
            for k in range(j2 - j1):
                results.append(WordResult(ref=None, got=got_words[j1 + k], status="extra"))

    denom = max(len(ref_words), len(got_words))
    score = matched_count / denom if denom > 0 else 0.0

    wrong_words = [
        w.ref for w in results
        if w.ref is not None and w.status in ("wrong", "missing")
    ]

    return PronunciationScore(
        score=round(score, 3),
        transcription=got_norm,
        reference=ref_norm,
        words=results,
        wrong_words=wrong_words,
    )


# ==========================================================
# Coaching (cách phát âm chuẩn): lưỡi, môi, hơi thở — gen bằng LLM
# ==========================================================
@dataclass
class CoachingItem:
    word: str
    phoneme: str        # ký âm IPA hoặc mô tả ngắn, vd "/θ/" hay "âm tr"
    heard_as: str       # Whisper nghe người dùng đọc thành gì
    context: str        # giải thích lỗi trong NGỮ CẢNH câu cụ thể + ảnh hưởng nghĩa
    kind: str           # "wrong" | "missing" | "unclear" — UI badge phân biệt
    tongue: str         # vị trí + cử động lưỡi
    lips: str           # khẩu hình môi
    airflow: str        # cách thở/đẩy hơi (có/không thanh quản)
    tip: str            # mẹo luyện cụ thể với câu này (1 câu ngắn)


@dataclass
class CoachingResult:
    summary: str                          # tóm tắt vấn đề chung (1-2 câu)
    items: list[CoachingItem] = field(default_factory=list)


@dataclass
class _WordIssue:
    """Phân loại 1 từ chưa đạt: wrong (nhầm âm), missing (bỏ qua), unclear (low-conf match)."""
    ref: str                    # từ trong reference
    got: str                    # Whisper nghe thành (rỗng nếu missing)
    kind: str                   # "wrong" | "missing" | "unclear"


# In-memory LRU cache cho coaching response (tránh gọi LLM lại cho cùng combo từ
# sai). Key = (language, tuple(sorted(words[:3]))). gemma2:2b chậm ~3-5s/call
# nên cache rất đáng. FIFO 200 entries.
_COACH_CACHE: "OrderedDict[tuple, CoachingResult]" = OrderedDict()
_COACH_CACHE_MAX = 200


def _coach_cache_get(key: tuple) -> Optional[CoachingResult]:
    if key in _COACH_CACHE:
        _COACH_CACHE.move_to_end(key)
        return _COACH_CACHE[key]
    return None


def _coach_cache_put(key: tuple, value: CoachingResult) -> None:
    _COACH_CACHE[key] = value
    _COACH_CACHE.move_to_end(key)
    while len(_COACH_CACHE) > _COACH_CACHE_MAX:
        _COACH_CACHE.popitem(last=False)


# Prompt template — tách riêng để dễ tinh chỉnh + reuse cho test
#
# QUAN TRỌNG: gemma2:2b nhỏ, dễ bị "cuốn" theo ngôn ngữ INPUT (tiếng Anh) khi
# coach cho reference text tiếng Anh. Phải repeat instruction TIẾNG VIỆT nhiều
# lần (đầu + cuối + user prompt) + có post-check fallback.
_COACH_SYSTEM_PROMPT = """\
[QUAN TRỌNG] TOÀN BỘ NỘI DUNG OUTPUT PHẢI VIẾT BẰNG TIẾNG VIỆT CÓ DẤU.
KHÔNG VIẾT TIẾNG ANH. KHÔNG VIẾT "the", "is", "and", "you"...
NẾU VIẾT TIẾNG ANH SẼ BỊ COI LÀ SAI HOÀN TOÀN.

Bạn là HUẤN LUYỆN VIÊN PHÁT ÂM người Việt, đang nói chuyện với học viên Việt \
Nam đang học ngoại ngữ. Bạn LUÔN giải thích bằng tiếng Việt như đang dạy trực \
tiếp tại lớp ở Hà Nội.

NHIỆM VỤ: Phân tích lỗi phát âm của học viên TRONG NGỮ CẢNH CÂU CỤ THỂ họ vừa \
đọc. KHÔNG đưa lời khuyên chung chung. Mỗi nhận xét phải gắn với từ học viên \
đọc sai và ÂM HỌC viên đọc nhầm thành (Whisper đã ghi lại).

QUY TẮC OUTPUT (rất nghiêm):
1. CHỈ trả về JSON hợp lệ — KHÔNG markdown, KHÔNG ```json fence, KHÔNG giải thích.
2. TOÀN BỘ chữ viết là TIẾNG VIỆT có dấu — KHÔNG để chữ tiếng Anh tự do như \
"tongue", "lips", "airflow", "the", "is", "and" trong câu mô tả (được phép \
giữ nguyên từ gốc cần luyện và ký âm IPA).
3. Schema:
{
  "summary": "1-2 câu nói về XU HƯỚNG lỗi chung của học viên trong CÂU NÀY",
  "items": [
    {
      "word": "<từ gốc trong câu>",
      "phoneme": "<IPA hoặc tên âm, vd /θ/ hoặc /tr/>",
      "heard_as": "<học viên đã đọc thành gì>",
      "context": "<TRONG CÂU NÀY, đọc sai thành X làm nghĩa hoặc cảm xúc khác đi thế nào>",
      "tongue": "<vị trí + cử động lưỡi cụ thể, 1 câu ≤ 25 từ>",
      "lips": "<khẩu hình môi cụ thể, 1 câu ≤ 25 từ>",
      "airflow": "<cách dùng hơi/thanh quản, 1 câu ≤ 25 từ>",
      "tip": "<mẹo luyện ÁP DỤNG VỚI CÂU NÀY, 1 câu ≤ 25 từ>"
    }
  ]
}
4. TỐI ĐA 3 từ trong items.
5. So sánh âm với tiếng Việt nếu giúp người Việt hình dung (vd: "giống âm 'th' \
trong 'thắng' nhưng nhẹ hơn").

VÍ DỤ ĐÚNG — 3 loại lỗi khác nhau:
{
  "summary": "Bạn có 3 nhóm lỗi: nhầm âm /θ/, nuốt 's' cuối, và đọc 'traveling' chưa đủ gọn ở âm /ɪŋ/.",
  "items": [
    {
      "word": "think",
      "phoneme": "/θɪŋk/",
      "heard_as": "tink",
      "context": "Trong câu 'I think it's great', đọc 'tink' khiến nghe Việt hóa rõ rệt — người bản xứ vẫn hiểu nhưng nhận ra ngay sai âm đầu.",
      "tongue": "Đặt đầu lưỡi nhẹ giữa hai hàng răng, lưỡi thò ra một chút.",
      "lips": "Hé mở tự nhiên, không tròn, không bè.",
      "airflow": "Thổi hơi nhẹ qua khe răng-lưỡi, KHÔNG rung thanh quản.",
      "tip": "Đặt ngón tay trước miệng đọc lại — phải cảm thấy hơi luồn qua đầu lưỡi ở 'think'."
    },
    {
      "word": "sounds",
      "phoneme": "/saʊndz/",
      "heard_as": "",
      "context": "Bạn nuốt mất /s/ cuối nên câu 'sounds fun' nghe thành 'soun fun', mất dấu số nhiều và làm câu cụt.",
      "tongue": "Sau khi đọc /nd/, đẩy lưỡi lên gần lợi và rít hơi thoát ra ngoài.",
      "lips": "Khép nhẹ, kéo nhẹ sang hai bên cho rõ /s/.",
      "airflow": "Đẩy thêm hơi 0.2 giây sau /d/ — không cắt câu sớm.",
      "tip": "Đọc 'sounds-fun' nối liền, kéo dài đuôi 's' chạm chữ 'f' tiếp theo."
    },
    {
      "word": "traveling",
      "phoneme": "/ˈtrævəlɪŋ/",
      "heard_as": "traveling",
      "context": "Từ này bạn đọc ĐÚNG nhưng âm /ɪŋ/ cuối bị nuốt nên Whisper không tự tin — cần đọc gọn rõ hơn để đạt 90%+.",
      "tongue": "Ở /ɪŋ/, nâng cuống lưỡi chạm vòm mềm, đầu lưỡi thả lỏng.",
      "lips": "Hé nhẹ, không cười, không tròn.",
      "airflow": "Hơi đi qua mũi (âm mũi), kéo dài 0.15 giây mới ngắt.",
      "tip": "Đọc 'tra-ve-LING' tách 3 âm tiết, nhấn nhẹ âm cuối với hơi mũi."
    }
  ]
}

[NHẮC LẠI LẦN CUỐI] TẤT CẢ field "summary", "context", "tongue", "lips", \
"airflow", "tip" PHẢI LÀ TIẾNG VIỆT CÓ DẤU. KHÔNG VIẾT TIẾNG ANH.
"""


def _build_coach_user_prompt(
    reference: str,
    transcription: str,
    issues: list[_WordIssue],
    language: str,
) -> str:
    """Pass cả 3 loại lỗi (wrong/missing/unclear) cho LLM với mô tả rõ."""
    if not issues:
        body = "(không có từ sai rõ rệt)"
    else:
        kind_label = {
            "wrong": "đọc NHẦM",
            "missing": "BỎ QUA, không đọc",
            "unclear": "đọc đúng từ nhưng âm KHÔNG RÕ (Whisper không tự tin)",
        }
        lines = []
        for i in issues[:6]:
            lbl = kind_label.get(i.kind, i.kind)
            if i.kind == "wrong":
                lines.append(f'  - "{i.ref}" → {lbl} thành "{i.got}"')
            elif i.kind == "missing":
                lines.append(f'  - "{i.ref}" → {lbl}')
            else:  # unclear
                lines.append(f'  - "{i.ref}" → {lbl}, cần phát âm gọn hơn')
        body = "\n".join(lines)
    return (
        f"Ngôn ngữ học: {language}\n"
        f"Câu MỤC TIÊU học viên cần đọc:\n  \"{reference}\"\n\n"
        f"Câu Whisper nghe học viên đọc:\n  \"{transcription}\"\n\n"
        f"Các từ chưa đạt 90%+ (3 loại lỗi):\n{body}\n\n"
        f"Hãy trả JSON theo schema. Với mỗi loại lỗi, coach KHÁC NHAU:\n"
        f"- 'wrong': giải thích âm nhầm sang đâu, cách sửa âm gốc.\n"
        f"- 'missing': lý do từ này dễ bị nuốt, cách giữ rõ trong câu.\n"
        f"- 'unclear': từ ĐÚNG rồi, chỉ cần đọc gọn/chuẩn hơn để Whisper tự tin.\n"
        f"Ưu tiên 3 từ ảnh hưởng nghĩa nhất khi phải chọn.\n\n"
        f"[CỰC KỲ QUAN TRỌNG] Tất cả nội dung trong các field 'summary', "
        f"'context', 'tongue', 'lips', 'airflow', 'tip' PHẢI VIẾT BẰNG "
        f"TIẾNG VIỆT CÓ DẤU. Ví dụ ĐÚNG: 'Đặt đầu lưỡi giữa hai hàng răng'. "
        f"Ví dụ SAI: 'Place tongue between teeth'. Tuyệt đối KHÔNG dùng tiếng "
        f"Anh trong các field giải thích."
    )


def _looks_like_vietnamese(text: str) -> bool:
    """
    Heuristic phát hiện tiếng Việt vs tiếng Anh.

    Quy tắc:
    1. Text quá ngắn (< 5 ký tự) → benefit of doubt, coi là OK
    2. Có ÍT NHẤT 1 ký tự có dấu Việt → tiếng Việt ✓
    3. Text dài (>25 chữ cái) KHÔNG có dấu Việt nào → KHÔNG phải tiếng Việt
       (câu coaching tiếng Việt thực tế >25 ký tự gần như chắc có dấu)
    4. Text trung bình không có dấu → benefit of doubt (có thể là từ ngắn,
       tên riêng, hay câu mệnh lệnh ngắn)

    Mục đích: phát hiện gemma2:2b "tiếng Anh hoá" output (bug phổ biến khi
    reference text là tiếng Anh — model fallback ngôn ngữ).
    """
    if not text or len(text.strip()) < 5:
        return True  # text quá ngắn → bỏ qua check, coi như OK
    # Ký tự có dấu tiếng Việt (đầy đủ NFC + NFD forms)
    viet_chars = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ"
    if any(c in viet_chars for c in text):
        return True
    # Không có dấu Việt nào. Đếm chữ cái (không tính khoảng trắng/dấu câu).
    letter_count = sum(1 for c in text if c.isalpha())
    if letter_count > 20:
        # Text dài mà không có dấu Việt nào → gần như chắc là tiếng Anh
        # Threshold 20 chữ cái ~ 4 từ tiếng Anh trung bình. Vietnamese
        # KHÔNG có dấu nào ở 4+ từ là hiện tượng cực hiếm.
        return False
    # Text trung bình/ngắn không dấu → benefit of doubt (vd "OK", "Vâng")
    return True


def _coaching_is_english(items: list[CoachingItem]) -> bool:
    """Check nếu phần lớn nội dung items là tiếng Anh."""
    if not items:
        return False
    # Concat all text fields → check tổng thể
    blob = " ".join(
        f"{i.context} {i.tongue} {i.lips} {i.airflow} {i.tip}"
        for i in items
    )
    return not _looks_like_vietnamese(blob)


def _extract_json_block(text: str) -> Optional[dict]:
    """LLM có khi wrap JSON trong ```json ... ``` hoặc kèm text → cố extract."""
    text = text.strip()
    # Trường hợp 1: cả response là JSON
    if text.startswith("{") and text.endswith("}"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    # Trường hợp 2: tìm block JSON đầu tiên
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    return None


def _fallback_coaching(
    issues: list[_WordIssue], reference_text: str, language: str
) -> CoachingResult:
    """Fallback khi LLM fail / parse JSON fail — không để UI trống."""
    items = []
    kind_text = {
        "wrong": ("đọc nhầm thành", "khác hẳn nghĩa gốc"),
        "missing": ("bị bỏ qua", "câu trở nên cụt"),
        "unclear": ("đọc đúng nhưng chưa rõ ràng", "âm chưa đủ gọn, Whisper không tự tin"),
    }
    for i in issues[:3]:
        verb, effect = kind_text.get(i.kind, ("đọc chưa chuẩn", "ảnh hưởng nghĩa"))
        got_repr = i.got or "(không phát ra)"
        items.append(CoachingItem(
            word=i.ref,
            phoneme="—",
            heard_as=got_repr,
            context=f'Trong câu, "{i.ref}" {verb} "{got_repr}" — {effect}.',
            kind=i.kind,
            tongue="Quan sát kỹ vị trí lưỡi khi nghe audio mẫu rồi bắt chước.",
            lips="Bắt chước khẩu hình môi từ audio mẫu.",
            airflow="Điều chỉnh hơi mạnh/nhẹ theo audio mẫu.",
            tip=f'Đọc chậm từ "{i.ref}" 3 lần rồi đọc cả câu lại.',
        ))
    return CoachingResult(
        summary="Hiện chưa gen được hướng dẫn chi tiết từ AI. Bạn hãy nghe lại audio và bắt chước từng âm trong câu.",
        items=items,
    )


def _extract_word_issues(
    reference_text: str,
    transcription: str,
    wrong_words: list[str],
) -> list[_WordIssue]:
    """
    Phân loại 3 dạng lỗi cho mỗi từ trong wrong_set:
    - wrong   : alignment đánh dấu replace → user đọc nhầm sang từ khác
    - missing : alignment đánh dấu delete → user bỏ qua, không đọc
    - unclear : alignment đánh dấu equal NHƯNG từ đó nằm trong wrong_set
                → text khớp, audio Whisper không chắc (low-confidence match)

    "unclear" là loại lỗi MỚI quan trọng: trước đây bị skip → coaching không
    nhắc đến từ vàng → user không cải thiện được. Giờ phân biệt rõ để LLM
    coach kiểu "đọc đúng từ nhưng âm chưa gọn".
    """
    ref_norm = _normalize_for_compare(reference_text)
    got_norm = _normalize_for_compare(transcription)
    ref_tokens = _tokenize(ref_norm)
    got_tokens = _tokenize(got_norm)

    wrong_set = {w.lower().strip() for w in wrong_words if w.strip()}
    if not wrong_set or not ref_tokens:
        return []

    matcher = SequenceMatcher(a=ref_tokens, b=got_tokens, autojunk=False)
    issues: list[_WordIssue] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            # Text khớp → unclear nếu từ này nằm trong wrong_set (low-conf)
            for k in range(i2 - i1):
                rw = ref_tokens[i1 + k]
                if rw in wrong_set:
                    issues.append(_WordIssue(ref=rw, got=rw, kind="unclear"))
        elif tag == "replace":
            n = min(i2 - i1, j2 - j1)
            for k in range(n):
                rw = ref_tokens[i1 + k]
                if rw in wrong_set:
                    issues.append(_WordIssue(
                        ref=rw, got=got_tokens[j1 + k], kind="wrong",
                    ))
            for k in range(n, i2 - i1):
                rw = ref_tokens[i1 + k]
                if rw in wrong_set:
                    issues.append(_WordIssue(ref=rw, got="", kind="missing"))
        elif tag == "delete":
            for k in range(i2 - i1):
                rw = ref_tokens[i1 + k]
                if rw in wrong_set:
                    issues.append(_WordIssue(ref=rw, got="", kind="missing"))
        # tag == "insert" → từ user thêm, không phải ref word, skip

    # Đảm bảo mọi wrong word đều có entry (nếu align không catch được)
    matched_refs = {i.ref for i in issues}
    for w in wrong_words:
        wl = w.lower().strip()
        if wl and wl not in matched_refs:
            issues.append(_WordIssue(ref=wl, got="", kind="missing"))
            matched_refs.add(wl)

    return issues[:6]


async def generate_coaching(
    reference_text: str,
    transcription: str,
    wrong_words: list[str],
    language: str,
) -> CoachingResult:
    """
    Sinh hướng dẫn phát âm chi tiết cho các từ sai TRONG NGỮ CẢNH câu cụ thể.

    Dùng LLM (gemma2:2b qua Ollama) — KHÔNG cần model audio mới.
    Có cache FIFO 200 để tránh gọi LLM cùng combo từ nhiều lần.
    """
    # Import lazy để tránh circular (llm_service → settings → DB...)
    from app.services.llm_service import chat_with_ollama

    if not wrong_words:
        return CoachingResult(
            summary="Bạn phát âm khá đều — không có từ nào sai rõ rệt. Tiếp tục luyện đoạn dài hơn.",
            items=[],
        )

    # Phân loại 3 dạng lỗi: wrong/missing/unclear (low-conf) → đưa vào prompt
    issues = _extract_word_issues(reference_text, transcription, wrong_words)
    if not issues:
        return CoachingResult(
            summary="Không xác định được từ sai cụ thể.",
            items=[],
        )

    cache_key = (
        language.lower(),
        _normalize_for_compare(reference_text)[:120],
        tuple(sorted(f"{i.ref}|{i.kind}" for i in issues[:3])),
    )
    cached = _coach_cache_get(cache_key)
    if cached is not None:
        logger.info("Coaching cache HIT")
        return cached

    user_prompt = _build_coach_user_prompt(
        reference_text, transcription, issues, language
    )
    try:
        llm = await chat_with_ollama(
            messages=[{"role": "user", "content": user_prompt}],
            system_prompt=_COACH_SYSTEM_PROMPT,
        )
        parsed = _extract_json_block(llm.content)
        if not parsed:
            logger.warning("Coaching LLM trả không phải JSON: %s", llm.content[:200])
            # Retry 1 lần với prompt ép tiếng Việt hơn
            retry_prompt = user_prompt + (
                "\n\nLƯU Ý: Lần trước bạn trả không đúng JSON. Chỉ trả JSON "
                "thuần tuý, không markdown, viết tiếng Việt có dấu."
            )
            llm = await chat_with_ollama(
                messages=[{"role": "user", "content": retry_prompt}],
                system_prompt=_COACH_SYSTEM_PROMPT,
            )
            parsed = _extract_json_block(llm.content)
            if not parsed:
                return _fallback_coaching(issues, reference_text, language)

        # Map issue.ref → got để fill heard_as nếu LLM bỏ field
        issue_dict = {i.ref.lower(): i for i in issues}
        items: list[CoachingItem] = []
        for raw in parsed.get("items", [])[:3]:
            if not isinstance(raw, dict):
                continue
            word = str(raw.get("word", "")).strip()
            if not word:
                continue
            llm_heard = str(raw.get("heard_as", "")).strip()
            fallback_issue = issue_dict.get(word.lower())
            fallback_heard = fallback_issue.got if fallback_issue else ""
            kind = fallback_issue.kind if fallback_issue else "wrong"
            items.append(CoachingItem(
                word=word,
                phoneme=str(raw.get("phoneme", "")).strip() or "—",
                heard_as=llm_heard or fallback_heard,
                context=str(raw.get("context", "")).strip(),
                kind=kind,
                tongue=str(raw.get("tongue", "")).strip(),
                lips=str(raw.get("lips", "")).strip(),
                airflow=str(raw.get("airflow", "")).strip(),
                tip=str(raw.get("tip", "")).strip(),
            ))

        if not items:
            return _fallback_coaching(issues, reference_text, language)

        # Post-check: nếu LLM output tiếng Anh → retry 1 lần với prompt mạnh hơn
        if _coaching_is_english(items):
            logger.warning(
                "Coaching output có vẻ là tiếng Anh, retry với prompt mạnh hơn"
            )
            retry_prompt = (
                "Lần trước bạn đã viết bằng TIẾNG ANH — đây là LỖI NGHIÊM "
                "TRỌNG. Học viên là người Việt, KHÔNG hiểu tiếng Anh tốt.\n\n"
                + user_prompt
                + "\n\nVIẾT LẠI TOÀN BỘ bằng TIẾNG VIỆT có dấu. Mọi câu giải "
                "thích phải bắt đầu bằng từ tiếng Việt như 'Đặt', 'Đẩy', "
                "'Hơi', 'Lưỡi', 'Môi'..."
            )
            try:
                llm2 = await chat_with_ollama(
                    messages=[{"role": "user", "content": retry_prompt}],
                    system_prompt=_COACH_SYSTEM_PROMPT,
                )
                parsed2 = _extract_json_block(llm2.content)
                if parsed2:
                    items2: list[CoachingItem] = []
                    for raw in parsed2.get("items", [])[:3]:
                        if not isinstance(raw, dict):
                            continue
                        word = str(raw.get("word", "")).strip()
                        if not word:
                            continue
                        fb_issue = issue_dict.get(word.lower())
                        items2.append(CoachingItem(
                            word=word,
                            phoneme=str(raw.get("phoneme", "")).strip() or "—",
                            heard_as=str(raw.get("heard_as", "")).strip()
                                or (fb_issue.got if fb_issue else ""),
                            context=str(raw.get("context", "")).strip(),
                            kind=fb_issue.kind if fb_issue else "wrong",
                            tongue=str(raw.get("tongue", "")).strip(),
                            lips=str(raw.get("lips", "")).strip(),
                            airflow=str(raw.get("airflow", "")).strip(),
                            tip=str(raw.get("tip", "")).strip(),
                        ))
                    if items2 and not _coaching_is_english(items2):
                        items = items2
                        parsed = parsed2  # dùng summary của retry luôn
            except Exception as e:
                logger.warning("Retry tiếng Việt fail: %s", e)
            # Nếu retry vẫn English → fallback static (tiếng Việt cứng)
            if _coaching_is_english(items):
                logger.warning("Retry vẫn English → fallback static")
                return _fallback_coaching(issues, reference_text, language)

        result = CoachingResult(
            summary=str(parsed.get("summary", "")).strip()
            or "Một số từ phát âm chưa chuẩn — xem hướng dẫn chi tiết bên dưới.",
            items=items,
        )
        _coach_cache_put(cache_key, result)
        return result
    except Exception as e:
        logger.exception("Coaching generation failed: %s", e)
        return _fallback_coaching(issues, reference_text, language)
