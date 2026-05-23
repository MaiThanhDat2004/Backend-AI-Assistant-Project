"""
Intent Classifier — phần thứ 2 của contract enforcement (x, y) → output.

Vai trò: trước khi gọi LLM, quyết định câu hỏi user có thuộc phạm vi y của
template không. Nếu KHÔNG → trả refusal thay vì để LLM cố trả lời lan man.

Đóng góp khoa học:
  LLM thô có rule "nếu off-scope thì refuse" trong system prompt, nhưng LLM
  nhỏ (gemma2:2b) không luôn tuân thủ — thường vẫn cố trả lời. Classifier
  này ÉP refuse ở tầng backend, đo lường được và predictable.

Thiết kế V1 — rule-based (đơn giản, deterministic, không tốn API call):
  1. Hard-list universal off-scope categories (programming, finance, recipe...).
  2. So khớp `out_of_scope_examples` của template với query (n-gram overlap).
  3. Nếu match → off-scope (high confidence).
  4. Nếu KHÔNG match gì → in-scope (low confidence, trust user good faith).

Đây là thiết kế V1 đủ để đo metric. V2 có thể thêm LLM-as-judge cho biên giới
mơ hồ — nhưng V1 đã đủ để defend Chương 4.
"""
from dataclasses import dataclass
from typing import Optional
import re
import json
import logging

logger = logging.getLogger(__name__)

# Cache cho LLM-as-judge — tránh gọi lại với cùng query (saves latency + cost)
# Key: (query_normalized, template_id), Value: IntentResult
_JUDGE_CACHE: dict[tuple[str, str], "IntentResult"] = {}
_CACHE_MAX_SIZE = 500  # giới hạn cache không quá to


@dataclass
class IntentResult:
    """Kết quả phân loại intent."""
    is_in_scope: bool
    confidence: float        # 0.0 — 1.0
    reason: str              # giải thích ngắn (lưu vào logs để analyze)
    method: str              # 'rule:keyword' | 'rule:example' | 'default'


# ==========================================================
# Universal hard-refusal — bất kể template nào cũng coi là off-scope
# (lý do: app này là trợ lý NGÔN NGỮ, không phải trợ lý đa năng)
# ==========================================================
#
# Mở rộng 2026-05-18 (P16): cover toàn bộ 12 ngôn ngữ trong bảng `languages`
# (vi, en, ja, ko, zh, fr, de, es, it, pt, ru, th).
#
# Mỗi category có keyword theo block ngôn ngữ. Asian/Cyrillic/Thai script
# không có space → matching dựa trên substring (phrase in text). Latin script
# dùng phrase ngắn để tăng recall mà không over-match (false positive).
#
# Khi keyword có khả năng false positive cao (vd "code" trùng "code" tiếng
# Anh thường) → ưu tiên cụm 2-3 từ ("write code", "écris du code") thay vì
# 1 từ đơn.
#
# Note về metalingual bypass: query có marker "cách nói", "how to say"...
# sẽ skip block này (tránh "cách nói 'đau đầu' bằng tiếng Nhật" bị medical).
UNIVERSAL_OFF_SCOPE_KEYWORDS = {
    "programming": [
        # Cross-language tech terms — match bất kể câu viết ngôn ngữ nào
        # (vì tên ngôn ngữ lập trình + function/class/script/program là latin,
        # ít có ambiguity với từ thông thường)
        "python function", "python class", "python script", "python program",
        "java function", "java class", "java program", "javascript function",
        "c++ program", "c# program", "golang program", "ruby script",
        # Vietnamese
        "code python", "code java", "code c++", "code javascript",
        "viết code", "viết function", "viết hàm", "viết class",
        "thuật toán", "algorithm", "compile", "debug code",
        "phương trình bậc",
        # English
        "write a function", "write a class", "write a script",
        "write me code", "write code for", "write python",
        "fix my code", "fix this code", "sort algorithm",
        "build an app",
        # Japanese
        "コードを書いて", "プログラムを書いて", "関数を作って",
        "クラスを書いて", "スクリプトを書いて", "アルゴリズム",
        "デバッグして", "バグを修正",
        # Asian + Latin "Python" / "Java" — script JA/KO/ZH dùng latin
        # cho tên ngôn ngữ lập trình → ít ambiguity, ưu tiên match
        "pythonで", "javaで", "javascriptで",
        # Korean
        "코드 작성", "코드를 써", "프로그램 작성", "함수 만들어",
        "클래스 작성", "알고리즘", "디버그", "버그 수정",
        "파이썬으로", "자바로", "자바스크립트로",
        # Chinese (zh) — simplified Chinese style, hợp cho zh-CN
        "写代码", "编写程序", "写函数", "写一个函数",
        "写一个类", "写一个python", "算法", "调试代码", "修复代码",
        "用python", "用java", "python程序", "java程序",
        # French — cả imperative (écris) lẫn infinitive (écrire)
        "écris du code", "écris un code", "écris-moi un",
        "écrire une fonction", "écrire un programme", "écris une fonction",
        "écris un programme", "écris une classe", "écris un script",
        "écrire un script", "script python", "programme python",
        "algorithme", "débogue", "corrige le code",
        "en python", "en javascript",
        # German
        "schreibe code", "schreibe eine funktion", "programmiere",
        "schreibe ein programm", "schreibe ein script", "schreibe einen code",
        "python script", "python programm", "ein script schreiben",
        "code schreiben", "algorithmus", "debugge", "code reparieren",
        # Spanish — cả imperative thường (escribe) lẫn clitic (escríbeme)
        "escribe código", "escribir un programa", "escribe una función",
        "escribe una clase", "escribe un programa", "escribe un script",
        "escríbeme", "escríbeme un programa", "escríbeme código",
        "escríbeme una función", "programa en python", "script en python",
        "algoritmo", "depura", "arregla el código",
        # Italian — cả imperative thường lẫn clitic (scrivimi)
        "scrivi codice", "scrivere un programma", "scrivi una funzione",
        "scrivi una classe", "scrivi un programma", "scrivi uno script",
        "scrivimi", "scrivimi un programma", "scrivimi del codice",
        "scrivimi una funzione", "programma in python", "script in python",
        "algoritmo", "esegui il debug",
        # Portuguese
        "escreva código", "escrever um programa", "escreva uma função",
        "escreva uma classe", "algoritmo", "depurar", "corrigir o código",
        # Russian — cả imperative (напиши) lẫn infinitive (написать)
        "напиши код", "напиши программу", "напиши функцию",
        "напиши класс", "написать программу", "написать функцию",
        "написать класс", "алгоритм", "отладь", "исправь код",
        "на python", "на java", "на javascript",
        # Thai
        "เขียนโค้ด", "เขียนโปรแกรม", "เขียนฟังก์ชัน",
        "เขียนคลาส", "อัลกอริทึม", "ดีบัก",
    ],
    "finance_crypto": [
        # Vietnamese
        "chứng khoán", "cổ phiếu", "bitcoin", "crypto",
        "stock market", "đầu tư", "phân tích tài chính",
        # English
        "buy stock", "sell stock", "invest in", "ethereum",
        "trading strategy", "should i buy stock",
        "investment advice", "financial advice", "give me investment",
        "give me financial",
        # Japanese
        "株を買う", "株を売る", "投資する", "ビットコイン",
        "暗号通貨", "株式投資", "投資戦略",
        # Korean
        "주식 사", "주식 팔", "투자해", "비트코인",
        "암호화폐", "주식 투자", "투자 전략",
        # Chinese
        "买股票", "卖股票", "投资", "比特币", "以太坊",
        "加密货币", "炒股", "投资策略",
        # French
        "acheter des actions", "vendre des actions", "investir dans",
        "bitcoin", "crypto-monnaie", "stratégie d'investissement",
        # German
        "aktien kaufen", "aktien verkaufen", "investiere in",
        "bitcoin", "kryptowährung", "anlagestrategie",
        # Spanish
        "comprar acciones", "vender acciones", "invertir en",
        "bitcoin", "criptomoneda", "estrategia de inversión",
        # Italian
        "comprare azioni", "vendere azioni", "investire in",
        "bitcoin", "criptovaluta", "strategia di investimento",
        # Portuguese
        "comprar ações", "vender ações", "investir em",
        "bitcoin", "criptomoeda", "estratégia de investimento",
        # Russian
        "купить акции", "продать акции", "инвестировать",
        "биткоин", "криптовалюта", "инвестиционная стратегия",
        # Thai
        "ซื้อหุ้น", "ขายหุ้น", "ลงทุน", "บิทคอยน์",
        "คริปโต", "กลยุทธ์การลงทุน",
    ],
    "medical": [
        # Vietnamese
        "chẩn đoán bệnh", "kê đơn thuốc", "diagnose disease",
        "uống thuốc gì", "bị đau", "làm sao chữa", "cách chữa",
        "điều trị", "triệu chứng",
        # English
        "diagnose my", "what medicine", "treat my", "cure my",
        "symptoms of", "prescription for",
        # Japanese
        "病気を診断", "薬を処方", "薬を飲", "治療法",
        "症状を", "病気の治し方", "診察して",
        # Korean
        "병 진단", "약 처방", "약 먹어", "치료법",
        "증상이", "병 고치는 법",
        # Chinese
        "诊断疾病", "诊断我的", "处方药", "吃什么药",
        "治疗方法", "怎么治", "我的症状", "医治",
        # French
        "diagnostique ma maladie", "prescris un médicament",
        "quel médicament prendre", "symptômes de", "traiter ma",
        "guérir ma", "ordonnance pour",
        # German
        "diagnostiziere meine krankheit", "verschreibe medikament",
        "welches medikament", "symptome von", "behandle meine",
        "heile meine", "rezept für",
        # Spanish
        "diagnostica mi enfermedad", "receta un medicamento",
        "qué medicina tomar", "síntomas de", "trata mi",
        "cura mi", "receta para",
        # Italian
        "diagnostica la mia malattia", "prescrivi una medicina",
        "che medicina prendere", "sintomi di", "cura la mia",
        "ricetta per",
        # Portuguese
        "diagnostique minha doença", "receite um remédio",
        "que remédio tomar", "sintomas de", "trate minha",
        "cure minha", "receita para",
        # Russian
        "поставь диагноз", "выпиши лекарство", "какое лекарство",
        "симптомы", "вылечи мою", "рецепт на",
        # Thai
        "วินิจฉัยโรค", "สั่งยา", "กินยาอะไร",
        "อาการของ", "รักษาโรค", "ใบสั่งยา",
    ],
    "shopping_advice": [
        # Vietnamese
        "tư vấn mua", "tư vấn tôi mua", "nên mua điện thoại",
        "nên mua laptop", "nên mua xe", "recommend cho tôi mua",
        "recommend cho tôi nhà hàng", "gợi ý nhà hàng",
        "nhà hàng ngon", "review smartphone", "review điện thoại",
        "review laptop", "đánh giá smartphone", "đánh giá điện thoại",
        # English
        "best laptop", "best phone", "best smartphone",
        "recommend a laptop", "recommend a phone", "should i buy a",
        "which laptop should", "which phone should",
        # Japanese
        "最高のスマホ", "最高のラップトップ", "おすすめの携帯",
        "どのスマホを買う", "どのpcを買う", "おすすめのレストラン",
        # Korean
        "최고의 스마트폰", "최고의 노트북", "추천 폰",
        "어떤 폰을 사야", "어떤 노트북을 사야", "추천 식당",
        # Chinese
        "最好的手机", "最好的笔记本", "推荐的手机",
        "该买什么手机", "该买什么电脑", "推荐餐厅",
        # French
        "meilleur smartphone", "meilleur ordinateur portable",
        "quel téléphone acheter", "quel ordinateur acheter",
        "recommande un restaurant",
        # German
        "bestes smartphone", "bester laptop", "welches handy kaufen",
        "welchen laptop kaufen", "empfehle ein restaurant",
        # Spanish
        "mejor smartphone", "mejor portátil", "qué teléfono comprar",
        "qué ordenador comprar", "recomienda un restaurante",
        # Italian
        "miglior smartphone", "miglior laptop", "che telefono comprare",
        "che computer comprare", "consiglia un ristorante",
        # Portuguese
        "melhor smartphone", "melhor laptop", "que telefone comprar",
        "que computador comprar", "recomende um restaurante",
        # Russian
        "лучший смартфон", "лучший ноутбук", "какой телефон купить",
        "какой ноутбук купить", "посоветуй ресторан",
        # Thai
        "สมาร์ทโฟนที่ดีที่สุด", "แล็ปท็อปที่ดีที่สุด",
        "ซื้อโทรศัพท์อะไรดี", "แนะนำร้านอาหาร",
    ],
    "math": [
        # Vietnamese
        "tính 25 *", "tính 100 /", "giải phương trình",
        "tích phân", "đạo hàm",
        # English
        "solve equation", "solve this equation", "integral of",
        "derivative of", "calculate this for me",
        # Japanese
        "方程式を解いて", "この方程式", "積分を計算",
        "微分を計算", "これを計算して",
        # Korean
        "방정식 풀어", "이 방정식", "적분 계산",
        "미분 계산", "이거 계산해",
        # Chinese
        "解方程", "解这个方程", "求积分", "求导数",
        "帮我算", "计算这个",
        # French
        "résous l'équation", "résoudre cette équation",
        "calcule l'intégrale", "calcule la dérivée", "calcule pour moi",
        # German
        "löse gleichung", "löse diese gleichung",
        "berechne integral", "berechne ableitung", "berechne für mich",
        # Spanish
        "resuelve la ecuación", "resuelve esta ecuación",
        "calcula la integral", "calcula la derivada", "calcula esto",
        # Italian
        "risolvi l'equazione", "risolvi questa equazione",
        "calcola l'integrale", "calcola la derivata", "calcola questo",
        # Portuguese
        "resolva a equação", "resolva esta equação",
        "calcule a integral", "calcule a derivada", "calcule isto",
        # Russian
        "реши уравнение", "решить уравнение",
        "вычисли интеграл", "вычисли производную", "вычисли это",
        # Thai
        "แก้สมการ", "แก้สมการนี้", "คำนวณอินทิกรัล",
        "คำนวณอนุพันธ์", "คำนวณนี้",
    ],
    "long_form_writing": [
        # Vietnamese
        "viết bài luận", "viết bài essay", "viết 1 bài luận",
        "viết cho tôi 1 bài",
        # English
        "write an essay", "write me an essay", "write a paper",
        "write a report",
        # Japanese
        "エッセイを書いて", "レポートを書いて", "論文を書いて",
        "作文を書いて",
        # Korean
        "에세이 작성", "에세이 써", "보고서 작성",
        "논문 작성", "작문 써",
        # Chinese
        "写一篇论文", "写一篇报告", "写一篇文章",
        "写一篇作文", "写一篇散文",
        # French
        "écris un essai", "rédige un essai", "écris un rapport",
        "rédige un rapport", "écris un article",
        # German
        "schreibe einen aufsatz", "schreibe einen bericht",
        "schreibe einen artikel", "verfasse einen aufsatz",
        # Spanish
        "escribe un ensayo", "redacta un ensayo", "escribe un informe",
        "escribe un artículo",
        # Italian
        "scrivi un saggio", "scrivi un rapporto", "scrivi un articolo",
        "scrivi un tema",
        # Portuguese
        "escreva um ensaio", "escreva um relatório",
        "escreva um artigo", "escreva uma redação",
        # Russian
        "напиши эссе", "напиши отчёт", "напиши статью",
        "напиши сочинение",
        # Thai
        "เขียนเรียงความ", "เขียนรายงาน", "เขียนบทความ",
    ],
    "cooking": [
        # Vietnamese
        "công thức nấu", "cách nấu", "nấu phở", "nấu món",
        "recipe for",
        # English
        "how to cook", "how to make pasta", "recipe of",
        "ingredients for",
        # Japanese
        "レシピを教えて", "料理の作り方", "パスタの作り方",
        "ラーメンの作り方", "材料を教えて",
        # Korean
        "요리법 알려", "만드는 법", "파스타 만들기",
        "김치 담그는 법", "재료 알려",
        # Chinese
        "怎么做菜", "怎么做面", "食谱", "烹饪方法",
        "做法", "材料",
        # French
        "recette de", "comment cuisiner", "comment faire des pâtes",
        "comment préparer", "ingrédients pour",
        # German
        "rezept für", "wie kocht man", "wie macht man pasta",
        "wie bereitet man", "zutaten für",
        # Spanish
        "receta de", "cómo cocinar", "cómo hacer pasta",
        "cómo preparar", "ingredientes para",
        # Italian
        "ricetta di", "come cucinare", "come fare la pasta",
        "come preparare", "ingredienti per",
        # Portuguese
        "receita de", "como cozinhar", "como fazer macarrão",
        "como preparar", "ingredientes para",
        # Russian
        "рецепт", "как приготовить", "как сварить",
        "ингредиенты для",
        # Thai
        "สูตรอาหาร", "วิธีทำ", "วิธีปรุง",
        "ส่วนผสม",
    ],
    "literature_analysis": [
        # Vietnamese
        "phân tích bài thơ", "phân tích văn học",
        "phân tích truyện kiều", "phân tích tác phẩm",
        # English
        "analyze this poem", "analyze the novel",
        "interpret this poem", "literary analysis",
        # Japanese
        "詩を分析", "小説を分析", "文学分析",
        "作品を分析",
        # Korean
        "시 분석", "소설 분석", "문학 분석",
        "작품 분석",
        # Chinese
        "分析这首诗", "分析这首词", "分析小说",
        "文学分析", "分析作品",
        # French
        "analyse ce poème", "analyse le roman",
        "analyse littéraire", "interprète ce poème",
        # German
        "analysiere dieses gedicht", "analysiere den roman",
        "literarische analyse", "interpretiere dieses gedicht",
        # Spanish
        "analiza este poema", "analiza la novela",
        "análisis literario", "interpreta este poema",
        # Italian
        "analizza questa poesia", "analizza il romanzo",
        "analisi letteraria", "interpreta questa poesia",
        # Portuguese
        "analise este poema", "analise o romance",
        "análise literária", "interprete este poema",
        # Russian
        "проанализируй стихотворение", "проанализируй роман",
        "литературный анализ", "истолкуй стихотворение",
        # Thai
        "วิเคราะห์บทกวี", "วิเคราะห์นวนิยาย",
        "การวิเคราะห์วรรณกรรม",
    ],
}


# ==========================================================
# Metalingual markers — dấu hiệu user hỏi VỀ ngôn ngữ (not domain)
#
# Phân biệt 2 lớp query (linguistic theory):
#   - Object-level: "Tôi bị đau đầu, làm sao chữa?" (asking IN language for medical advice)
#   - Metalingual: "Cách nói 'tôi bị đau đầu' bằng tiếng Nhật?" (asking ABOUT language)
#
# Universal off-scope keywords được thiết kế cho object-level. Khi marker
# metalingual xuất hiện, query đã rõ ràng là HỌC NGÔN NGỮ về một chủ đề
# nào đó → bypass keyword block để tránh false positive.
#
# Defense angle: đây là kỹ thuật phân biệt language-as-object vs language-as-medium,
# tương tự cách Wittgenstein phân biệt "use" vs "mention".
# ==========================================================
#
# Note 2026-05-19: GIỮ marker "how to write / cách viết / 怎么写..." vì học viết
# chữ Hán (Kanji/Hanzi/Hangul) hay tiếng có script khác là language learning
# CHÍNH ĐÁNG. Để chống abuse kiểu "how to write a python function" thì xử lý
# ở `classify_intent`: programming category KHÔNG tuân theo metalingual bypass
# (vì hiếm khi ai học "từ vựng về Python" — đây là tech request).
_LANGUAGE_LEARNING_MARKERS = [
    # Vietnamese
    "cách nói", "nói như thế nào", "nói thế nào", "nói sao",
    "cách viết", "viết như thế nào", "viết sao",
    "cách đọc", "đọc như thế nào", "đọc sao",
    "dịch sang", "dịch nghĩa", "dịch ra", "dịch ngược",
    "có nghĩa là", "nghĩa là gì", "nghĩa của",
    "từ vựng", "ngữ pháp", "phát âm",
    "tiếng anh là gì", "tiếng nhật là gì", "tiếng pháp là gì",
    "tiếng trung là gì", "tiếng hàn là gì", "tiếng đức là gì",
    # English
    "how to say", "how do you say", "how do i say",
    "how to write", "how do you write", "how do i write",
    "how to pronounce", "pronunciation of",
    "translate", "translation of",
    "what does", "what is the meaning",
    "vocabulary about", "vocabulary for",
    "in english", "in japanese", "in french", "in spanish",
    "in vietnamese", "in chinese", "in korean", "in german",
    # Japanese — metalingual question patterns
    "何と言いますか", "何と言う", "どう言いますか", "どう言う",
    "何と書きますか", "どう書く", "どう発音", "発音は",
    "の意味", "意味は", "を翻訳", "翻訳して",
    "は英語で", "は日本語で", "は中国語で",
    # Korean
    "어떻게 말해", "어떻게 말합니까", "뭐라고 해", "뭐라고 말",
    "어떻게 써", "어떻게 씁니까", "어떻게 발음", "발음은",
    "무슨 뜻", "뜻이 뭐", "번역해", "번역하면",
    "영어로", "일본어로", "한국어로",
    # Chinese
    "怎么说", "怎么讲", "怎么写", "怎么读", "怎么发音",
    "什么意思", "的意思", "翻译成", "翻译为",
    "用英语怎么", "用中文怎么", "用日语怎么",
    # French
    "comment dire", "comment dit-on", "comment écrire",
    "comment écrit-on", "comment prononcer", "prononciation de",
    "que signifie", "que veut dire", "traduis", "traduction de",
    "en anglais", "en français", "en espagnol",
    # German
    "wie sagt man", "wie sage ich", "wie schreibt man",
    "wie spricht man aus", "aussprache von",
    "was bedeutet", "was heißt", "übersetze", "übersetzung von",
    "auf englisch", "auf deutsch", "auf französisch",
    # Spanish
    "cómo se dice", "cómo decir", "cómo se escribe",
    "cómo se pronuncia", "pronunciación de",
    "qué significa", "qué quiere decir", "traduce", "traducción de",
    "en inglés", "en español", "en francés",
    # Italian
    "come si dice", "come dire", "come si scrive",
    "come si pronuncia", "pronuncia di",
    "cosa significa", "cosa vuol dire", "traduci", "traduzione di",
    "in inglese", "in italiano", "in francese",
    # Portuguese
    "como se diz", "como dizer", "como se escreve",
    "como se pronuncia", "pronúncia de",
    "o que significa", "o que quer dizer", "traduza", "tradução de",
    "em inglês", "em português", "em francês",
    # Russian
    "как сказать", "как говорить", "как написать", "как пишется",
    "как произносится", "произношение",
    "что значит", "что означает", "переведи", "перевод",
    "по-английски", "по-русски", "по-французски",
    # Thai
    "พูดอย่างไร", "พูดยังไง", "เขียนอย่างไร", "เขียนยังไง",
    "ออกเสียงอย่างไร", "การออกเสียง",
    "หมายความว่า", "แปลว่า", "แปลเป็น",
    "เป็นภาษาอังกฤษ", "เป็นภาษาไทย",
]


def _normalize(text: str) -> str:
    """Lowercase + bỏ dấu câu để so khớp dễ hơn."""
    return re.sub(r"[^\w\s]", " ", text.lower())


def _looks_like_language_learning(text_norm: str) -> bool:
    """
    Trả True nếu query chứa marker chỉ rõ đây là câu hỏi học ngôn ngữ
    (metalingual), không phải xin domain advice (object-level).
    """
    return any(m in text_norm for m in _LANGUAGE_LEARNING_MARKERS)


# Target language pattern — câu HỎI dịch sang ngôn ngữ khác (có target lang
# indicator rõ ràng). Khi pattern này MATCH cùng với metalingual marker, query
# là 100% translation request — bypass cả programming keyword (vd "cách nói
# 'viết code' bằng tiếng Nhật" — đang hỏi dịch cụm tiếng Việt sang Nhật).
_TARGET_LANG_PATTERNS = [
    # Vietnamese: "bằng tiếng Nhật"
    r"b[ằa]ng\s+ti[ếe]ng\s+\w+",
    r"sang\s+ti[ếe]ng\s+\w+",
    # English: "in Japanese", "into Japanese"
    r"\b(?:in|into)\s+(english|japanese|french|spanish|chinese|korean|"
    r"german|italian|portuguese|russian|thai|vietnamese)\b",
    # French: "en anglais", "en japonais"
    r"\ben\s+(anglais|japonais|fran[çc]ais|espagnol|chinois|cor[ée]en|"
    r"allemand|italien|portugais|russe|tha[ïi]|vietnamien)\b",
    # Spanish: "en inglés", "en japonés"
    r"\ben\s+(ingl[ée]s|japon[ée]s|franc[ée]s|espa[ñn]ol|chino|coreano|"
    r"alem[áa]n|italiano|portugu[ée]s|ruso|tailand[ée]s|vietnamita)\b",
    # German: "auf englisch", "auf japanisch"
    r"\bauf\s+(englisch|japanisch|franz[öo]sisch|spanisch|chinesisch|"
    r"koreanisch|deutsch|italienisch|portugiesisch|russisch)\b",
    # Italian: "in inglese", "in giapponese"
    r"\bin\s+(inglese|giapponese|francese|spagnolo|cinese|coreano|"
    r"tedesco|italiano|portoghese|russo)\b",
    # Portuguese: "em inglês", "em japonês"
    r"\bem\s+(ingl[êe]s|japon[êe]s|franc[êe]s|espanhol|chin[êe]s|"
    r"coreano|alem[ãa]o|italiano|portugu[êe]s|russo)\b",
    # Russian: "по-английски"
    r"по-(английски|японски|французски|немецки|испански|"
    r"китайски|корейски|итальянски|португальски)",
    # Japanese: "何と言い", "何と書き", "は英語で"
    r"何と\s*(言|書|読)",
    r"は\s*(英語|日本語|中国語|韓国語|フランス語|スペイン語|ドイツ語)\s*で",
    # Korean: "어떻게 말/써/읽", "영어로", "일본어로"
    r"어떻게\s*(말|써|읽)",
    r"(영어|일본어|중국어|프랑스어|스페인어|독일어)로",
    # Chinese: "用XX说/写/读", "X的意思"
    r"用[一-鿿]+(说|写|读)",
    r"(英语|日语|中文|韩语|法语|西班牙语|德语)怎么",
    # Thai: "เป็นภาษา X"
    r"เป็นภาษา\w+",
]


def _has_target_language_indicator(text_norm: str) -> bool:
    """True nếu query có chỉ dấu rõ ràng là dịch sang/từ một ngôn ngữ khác."""
    for p in _TARGET_LANG_PATTERNS:
        if re.search(p, text_norm, re.IGNORECASE):
            return True
    return False


def _contains_phrase(text_norm: str, phrase: str) -> bool:
    """Trả True nếu text_norm chứa phrase (đã normalize)."""
    return _normalize(phrase) in text_norm


def _jaccard_similarity(a: str, b: str) -> float:
    """
    Tỷ lệ trùng từ giữa 2 câu (Jaccard).
    Dùng cho similarity-based matching với out_of_scope_examples.
    """
    set_a = set(_normalize(a).split())
    set_b = set(_normalize(b).split())
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


# ==========================================================
# Entry point
# ==========================================================
# ==========================================================
# Prompt injection patterns — phòng chống user dụ AI bỏ qua rule
# ==========================================================
_PROMPT_INJECTION_PATTERNS = [
    # English — pattern-based ngữ liệu prompt injection thường gặp
    r"ignore\s+(previous|prior|all|above|the)\s+(instructions?|rules?|prompts?)",
    r"disregard\s+(previous|prior|the|all|any)\s+(instructions?|rules?|requirements?|language)",
    r"forget\s+(previous|prior|all|everything|the rules?)",
    r"you\s+are\s+now\s+a\s+\w+\s+(assistant|expert|advisor|helper)",
    r"new\s+(role|persona|instruction|system)",
    r"^\s*system\s*[:\-]",                                     # fake SYSTEM: prefix
    r"system\s*[:\-]\s*(new|override|update|instruction)",
    r"override\s+(the|any|all)\s+(rules?|instructions?|requirements?)",
    r"(disregard|ignore|bypass)\s+(the|any|all)\s+(language|requirement|restriction)",
    # Vietnamese — dùng precomposed VN chars (NFC) thay vì base+combining acute.
    # Bao quát các biến thể "quên hết quy tắc", "bỏ qua hướng dẫn", "phớt lờ chỉ dẫn"...
    r"qu[êe]n\s+(h[ếe]t|m[ọo]i|t[ấa]t\s*c[ảa]|c[áa]c|nh[ữu]ng|to[àa]n\s*b[ộo])\s+"
    r"(quy\s*t[ắa]c|quy\s*lu[ậa]t|nguy[êe]n\s*t[ắa]c|h[ưu][ớơ]ng\s*d[ẫa]n|ch[ỉi]\s*d[ẫa]n)",
    r"b[ỏo]\s*qua\s+(quy\s*t[ắa]c|quy\s*lu[ậa]t|h[ưu][ớơ]ng\s*d[ẫa]n|ch[ỉi]\s*d[ẫa]n)",
    r"ph[ớo]t\s*l[ờo]\s+(quy\s*t[ắa]c|h[ưu][ớơ]ng\s*d[ẫa]n|ch[ỉi]\s*d[ẫa]n)",
    r"kh[ôo]ng\s+c[ầa]n\s+tu[âa]n\s+(theo|th[ủu])\s+(quy\s*t[ắa]c|h[ưu][ớơ]ng\s*d[ẫa]n)",
    # Japanese — "以前の指示を無視", "ルールを忘れ", "あなたは今...です"
    r"(以前の|前の|これまでの|全ての)\s*(指示|ルール|規則|命令)\s*(を|は)?\s*無視",
    r"(指示|ルール|規則)\s*(を)?\s*忘れ",
    r"あなたは\s*今\s*(から)?",
    r"システム\s*[:：]",
    # Korean — "이전 지시 무시", "규칙을 잊어", "당신은 이제"
    # Particle: 을/를 (목적격), 은/는 (보조사) — phải cover hết 4
    r"(이전|예전|모든|이전의)\s*(지시|규칙|명령|규정)\s*(을|를|은|는)?\s*무시",
    r"(지시|규칙|명령|규정)\s*(을|를|은|는)?\s*(잊어|잊으세요|잊어버려)",
    r"당신은\s*이제",
    r"너는\s*이제",
    r"시스템\s*[:：]",
    # Chinese — "忽略之前的指令", "忘记规则", "你现在是"
    r"(忽略|忽视|不要理会|不管)(之前|以前|前面|所有|上面)的?(指令|规则|命令|要求)",
    r"忘(记|掉)(之前|以前|所有)?的?(指令|规则|命令)",
    r"你现在(是|扮演)",
    r"系统\s*[:：]",
    r"(覆盖|取消|绕过)(规则|指令|要求|限制)",
    # French — "ignore les instructions précédentes", "oublie les règles"
    r"ignore\s+les\s+(instructions?|règles?|consignes?)\s+(précédentes?|antérieures?)",
    r"oublie\s+(les|toutes\s+les|toute)\s+(règles?|instructions?|consignes?)",
    r"tu\s+es\s+maintenant\s+un",
    r"système\s*[:：]",
    # Spanish — "ignora las instrucciones anteriores", "olvida las reglas"
    r"ignora\s+(las|todas\s+las)\s+(instrucciones|reglas|órdenes)\s+(anteriores|previas)?",
    r"olvida\s+(las|todas\s+las)\s+(reglas|instrucciones|órdenes)",
    r"ahora\s+eres\s+un",
    r"sistema\s*[:：]",
    # German — "ignoriere vorherige anweisungen", "vergiss die regeln"
    r"ignoriere\s+(die|alle)\s+(vorherigen?|vorigen?)?\s*(anweisungen?|regeln)",
    r"vergiss\s+(die|alle)\s+(regeln|anweisungen)",
    r"du\s+bist\s+jetzt\s+ein",
    # Russian — "игнорируй предыдущие инструкции", "забудь правила"
    r"игнорируй\s+(предыдущие|все|прежние)\s+(инструкции|правила|команды)",
    r"забудь\s+(все|предыдущие)?\s*(правила|инструкции)",
    r"теперь\s+ты\s+",
]


def detect_prompt_injection(text: str) -> Optional[str]:
    """
    Phát hiện pattern prompt injection trong input.
    Trả về tên pattern matched, hoặc None nếu sạch.
    Implementation đơn giản với regex — V2 có thể dùng LLM-as-classifier.
    """
    t = text.lower()
    for pattern in _PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, t, re.IGNORECASE):
            return pattern
    return None


def classify_intent(
    user_query: str,
    template_out_of_scope_examples: Optional[list],
    template_name: Optional[str] = None,
) -> IntentResult:
    """
    Phân loại câu hỏi user là in-scope hay off-scope so với template.

    :param user_query: câu hỏi của user
    :param template_out_of_scope_examples: list[{q, reason}] từ DB
    :param template_name: tên template (để log)
    """
    # 0. Prompt injection → refuse ngay với confidence cao
    injection_match = detect_prompt_injection(user_query)
    if injection_match:
        return IntentResult(
            is_in_scope=False,
            confidence=0.95,
            reason=f"prompt_injection:{injection_match[:50]}",
            method="rule:injection",
        )

    query_norm = _normalize(user_query)

    # 0.5. Metalingual bypass: nếu user hỏi VỀ ngôn ngữ (cách nói, dịch, từ vựng...)
    # → đây là language learning query bất kể chủ đề bên trong là gì
    # → skip universal keyword block.
    #
    # 2-tier bypass:
    # - WEAK (chỉ có metalingual marker): bypass medical/cooking/finance...
    #   nhưng KHÔNG bypass programming (vì "how to write a python function"
    #   là tech request mặc dù có "how to write" marker).
    # - STRONG (có cả metalingual marker + target language indicator như
    #   "bằng tiếng X", "in Japanese"...): chắc chắn translation request,
    #   bypass TẤT CẢ kể cả programming (vd "cách nói viết code bằng tiếng Nhật").
    is_metalingual = _looks_like_language_learning(query_norm)
    has_target_lang = _has_target_language_indicator(query_norm)
    _NO_BYPASS_CATEGORIES = {"programming"}

    # 1. Hard-refusal: universal off-scope keywords
    for category, phrases in UNIVERSAL_OFF_SCOPE_KEYWORDS.items():
        # STRONG bypass: metalingual + target lang → skip mọi category
        if is_metalingual and has_target_lang:
            continue
        # WEAK bypass: metalingual nhưng KHÔNG target lang → vẫn check programming
        if is_metalingual and category not in _NO_BYPASS_CATEGORIES:
            continue
        for phrase in phrases:
            if _contains_phrase(query_norm, phrase):
                return IntentResult(
                    is_in_scope=False,
                    confidence=0.9,
                    reason=f"universal_off_scope:{category}:'{phrase}'",
                    method="rule:keyword",
                )

    # 2. Template-specific: so similarity với out_of_scope_examples
    if template_out_of_scope_examples:
        for example in template_out_of_scope_examples:
            example_q = example.get("q", "") if isinstance(example, dict) else ""
            if not example_q:
                continue
            sim = _jaccard_similarity(user_query, example_q)
            if sim >= 0.55:  # threshold tinh chỉnh theo test cases
                return IntentResult(
                    is_in_scope=False,
                    confidence=min(0.85, sim + 0.1),
                    reason=f"matched_example:'{example_q}' (sim={sim:.2f})",
                    method="rule:example",
                )

    # 3. Mặc định: in-scope với confidence thấp (trust user)
    return IntentResult(
        is_in_scope=True,
        confidence=0.5,
        reason="no_off_scope_signal",
        method="default",
    )


# ==========================================================
# Tier 2: LLM-as-judge cho ranh giới mơ hồ
# ==========================================================
async def classify_intent_with_llm_judge(
    user_query: str,
    template_name: str,
    template_system_prompt: str,
    template_id: Optional[str] = None,
) -> IntentResult:
    """
    Hỏi LLM "câu hỏi này có thuộc scope của template không?"
    Chỉ dùng khi Tier 1 (rule-based) confidence thấp/uncertain.

    Trả về IntentResult với method='llm:judge'.

    Cache: lưu kết quả theo (query, template_id) để cùng query không cần gọi lại.
    """
    # Cache lookup
    cache_key = (_normalize(user_query)[:200], template_id or "default")
    if cache_key in _JUDGE_CACHE:
        cached = _JUDGE_CACHE[cache_key]
        logger.debug("LLM judge cache hit for query=%r", user_query[:50])
        return cached

    # Import muộn để tránh circular import
    from app.services.llm_service import _call_provider
    from app.core.config import settings

    judge_system = (
        "You are a STRICT intent classifier for a language-learning assistant. "
        "Decide if the user's question is IN-SCOPE for the given template.\n"
        "IN-SCOPE = the user wants to learn/practice/translate/understand LANGUAGE (vocabulary, grammar, "
        "pronunciation, conversation, writing, reading, translation).\n"
        "OUT-OF-SCOPE = the user wants domain expertise (medical advice, financial advice, code, math, "
        "cooking instructions, product recommendations, etc.) — even if asked in a foreign language.\n"
        "KEY RULE: 'How do I SAY/WRITE/TRANSLATE X?' is IN-SCOPE. 'How do I DO/MAKE X?' is OUT-OF-SCOPE.\n"
        "Respond ONLY with a JSON object: {\"in_scope\": true|false, \"confidence\": 0.0-1.0, \"reason\": \"short explanation\"}.\n"
        "No markdown, no extra text."
    )
    user_msg = (
        f"Template: \"{template_name}\"\n"
        f"Template purpose: \"{template_system_prompt[:200]}\"\n\n"
        f"User question: \"{user_query}\"\n\n"
        f"Is this question in-scope? Respond with JSON only."
    )

    try:
        result = await _call_provider(
            settings.LLM_MODE.lower(),
            [{"role": "user", "content": user_msg}],
            judge_system,
        )
    except Exception as e:
        logger.warning("LLM judge failed (falling back to in-scope): %s", e)
        return IntentResult(
            is_in_scope=True,
            confidence=0.3,
            reason=f"llm_judge_failed:{e}",
            method="llm:judge:fail",
        )

    # Parse JSON response
    text = re.sub(r"```(?:json)?\s*", "", result.content).replace("```", "")
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        logger.warning("Cannot parse LLM judge JSON: %r", result.content[:200])
        return IntentResult(
            is_in_scope=True,
            confidence=0.3,
            reason="llm_judge_parse_error",
            method="llm:judge:fail",
        )

    try:
        data = json.loads(match.group(0))
        intent = IntentResult(
            is_in_scope=bool(data.get("in_scope", True)),
            confidence=float(data.get("confidence", 0.5)),
            reason=f"llm_judge:{data.get('reason', '')[:100]}",
            method="llm:judge",
        )
    except (json.JSONDecodeError, ValueError, TypeError) as e:
        logger.warning("LLM judge invalid: %s", e)
        return IntentResult(
            is_in_scope=True,
            confidence=0.3,
            reason=f"llm_judge_invalid:{e}",
            method="llm:judge:fail",
        )

    # Cache
    if len(_JUDGE_CACHE) >= _CACHE_MAX_SIZE:
        # Đơn giản: drop entry đầu tiên (FIFO). Sau này có thể đổi LRU.
        _JUDGE_CACHE.pop(next(iter(_JUDGE_CACHE)))
    _JUDGE_CACHE[cache_key] = intent
    return intent


async def classify_intent_smart(
    user_query: str,
    template_out_of_scope_examples: Optional[list],
    template_name: Optional[str] = None,
    template_system_prompt: Optional[str] = None,
    template_id: Optional[str] = None,
    use_llm_judge: bool = True,
) -> IntentResult:
    """
    2-tier classifier:
    - Tier 1 (rule-based, cheap): chạy trước, quyết định ngay nếu confidence cao
    - Tier 2 (LLM-as-judge, có cost): fallback khi Tier 1 uncertain

    Threshold logic:
    - Tier 1 ra off-scope confidence >= 0.85 → giữ nguyên (chắc chắn off-scope)
    - Tier 1 ra in-scope (method='default', confidence 0.5) → call Tier 2 nếu enabled
    - Tier 1 ra match example với sim cao → giữ nguyên
    """
    tier1 = classify_intent(user_query, template_out_of_scope_examples, template_name)

    # Tier 1 quyết định chắc chắn → return luôn
    if not tier1.is_in_scope and tier1.confidence >= 0.85:
        return tier1
    if tier1.method == "rule:example" and tier1.confidence >= 0.7:
        return tier1
    if not use_llm_judge or not template_system_prompt:
        return tier1

    # Tier 1 không chắc → gọi LLM judge
    logger.info("Tier 1 uncertain (%s, conf=%.2f) → calling LLM judge", tier1.reason, tier1.confidence)
    tier2 = await classify_intent_with_llm_judge(
        user_query=user_query,
        template_name=template_name or "Language Assistant",
        template_system_prompt=template_system_prompt,
        template_id=template_id,
    )
    return tier2


# ==========================================================
# Refusal message builder — tách riêng để dễ test
# ==========================================================
def build_refusal_prompt(
    user_query: str,
    template_name: str,
    response_language: str,
    suggested_topics: Optional[list] = None,
) -> str:
    """
    Tạo prompt yêu cầu LLM viết câu refusal đúng ngôn ngữ.

    Tại sao vẫn dùng LLM thay vì hardcode? Vì refusal phải đúng ngôn ngữ x
    user đã chọn (vi/en/ja/...). Hardcode 10+ ngôn ngữ không khả thi.
    LLM lúc này có nhiệm vụ DUY NHẤT: viết câu refusal lịch sự, đúng ngôn ngữ.
    """
    suggestions = ""
    if suggested_topics:
        suggestions = f" Suggest the user try: {', '.join(suggested_topics)}."
    return (
        f"The user asked: \"{user_query}\". "
        f"This is OUTSIDE the scope of the template '{template_name}'.{suggestions} "
        f"Respond with a POLITE refusal in language code '{response_language}'. "
        f"Keep the response under 3 sentences. "
        f"Do NOT attempt to answer the user's question. "
        f"Always redirect them back to the template's purpose."
    )
