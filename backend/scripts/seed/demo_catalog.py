"""PR 展示用的固定資料：帳號、課程、活動、對話內容（說明見 docs/PR展示.md）。"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.core.enums import UserRole
from scripts.seed.catalog import SeedAccount


def demo_id(number: int) -> UUID:
    """Fixed ids, apart from the core catalog's 101 / 201."""
    return UUID(f"00000000-0000-4000-8000-0000000d{number:04d}")


MODEL_ID = "openai/gpt-6-luna"
CONTENT_LANGUAGE = "zh-TW"

# --- 帳號（密碼都是 catalog.SHARED_PASSWORD） ---
TEACHER = SeedAccount("demo-teacher", "王老師", UserRole.TEACHER)
KEY_TEACHER = SeedAccount("demo-teacher-key", "陳老師", UserRole.TEACHER)
NO_SETUP_TEACHER = SeedAccount("demo-teacher-nokey", "黃老師", UserRole.TEACHER)
NEW_TEACHER = SeedAccount("demo-teacher-new", "林老師", UserRole.TEACHER)
TA = SeedAccount("demo-ta", "許家豪", UserRole.USER)
LIMITED_TA = SeedAccount("demo-ta-limited", "吳佩珊", UserRole.USER)
STUDENT_1 = SeedAccount("demo-s01", "王小明", UserRole.USER)
STUDENT_2 = SeedAccount("demo-s02", "李佳穎", UserRole.USER)
STUDENT_3 = SeedAccount("demo-s03", "張博宇", UserRole.USER)
STUDENT_4 = SeedAccount("demo-s04", "陳怡君", UserRole.USER)
STUDENT_5 = SeedAccount("demo-s05", "林子晴", UserRole.USER)
ENGLISH_STUDENT = SeedAccount("demo-en", "Emma Clark", UserRole.USER)
NEW_STUDENT = SeedAccount("demo-new", "鄭心怡", UserRole.USER)
LEFT_STUDENT = SeedAccount("demo-left", "周柏翰", UserRole.USER)
BLOCKED_STUDENT = SeedAccount("demo-blocked", "謝宜蓁", UserRole.USER)

DEMO_ACCOUNTS: tuple[SeedAccount, ...] = (
    TEACHER,
    KEY_TEACHER,
    NO_SETUP_TEACHER,
    NEW_TEACHER,
    TA,
    LIMITED_TA,
    STUDENT_1,
    STUDENT_2,
    STUDENT_3,
    STUDENT_4,
    STUDENT_5,
    ENGLISH_STUDENT,
    NEW_STUDENT,
    LEFT_STUDENT,
    BLOCKED_STUDENT,
)
COURSE_STUDENTS = (
    STUDENT_1,
    STUDENT_2,
    STUDENT_3,
    STUDENT_4,
    STUDENT_5,
    ENGLISH_STUDENT,
)
ACCOUNT_NOTES = {
    TEACHER.account_id: "主要示範課程的老師，有一把示範 API key",
    KEY_TEACHER.account_id: "有兩把示範 API key，預設模型是 GPT-6.1 Terra",
    NO_SETUP_TEACHER.account_id: "還沒有設定 API key",
    NEW_TEACHER.account_id: "第一次登入，要先改密碼",
    TA.account_id: "助教，有全部四項權限",
    LIMITED_TA.account_id: "助教，只有「檢視學生名單」權限",
    STUDENT_1.account_id: "對話進行中（2 回合，有查詢紀錄）；另有一份完成的報告",
    STUDENT_2.account_id: "對話已達成目標，等學生選擇結束或繼續",
    STUDENT_3.account_id: "對話只剩 1 回合；另有一份回合用完的報告",
    STUDENT_4.account_id: "報告產生失敗，可以重試",
    STUDENT_5.account_id: "還沒開始對話；另有一份沒有作答的報告",
    ENGLISH_STUDENT.account_id: "偏好語言是英文，開場訊息和報告已有英文和西班牙文翻譯",
    NEW_STUDENT.account_id: "還沒加入課程",
    LEFT_STUDENT.account_id: "退出過課程，可以再用課程代碼加入",
    BLOCKED_STUDENT.account_id: "在黑名單中，不能用課程代碼加入",
}

# --- 課程（代碼要符合 INVITE_ALPHABET 和 8 碼，才能真的用來加入） ---
COURSE_ID = demo_id(1)
COURSE_NAME = "人工智慧與社會（Demo）"
COURSE_DESCRIPTION = (
    "PR 展示用的課程。從作文評分、校園點名等生活情境，討論哪些決定可以交給 AI。"
)
COURSE_CODE = "DEMAAA22"
KEY_COURSE_ID = demo_id(2)
KEY_COURSE_NAME = "環境倫理（Demo）"
KEY_COURSE_CODE = "DEMBBB33"
NO_SETUP_COURSE_ID = demo_id(3)
NO_SETUP_COURSE_NAME = "媒體識讀（Demo）"
NO_SETUP_COURSE_CODE = "DEMCCC44"

# --- 活動 ---
SETUP_TOPIC_ID = demo_id(11)
OPEN_TOPIC_ID = demo_id(12)
DRAFT_TOPIC_ID = demo_id(13)
PUBLISHED_TOPIC_ID = demo_id(14)
KEY_TOPIC_ID = demo_id(15)


@dataclass(frozen=True, slots=True)
class DemoTopic:
    id: UUID
    course_id: UUID
    stage: str
    title: str
    core_question: str
    inquiry_focus: str
    background_info: str
    opening_message: str
    age_band: str = "16-18"
    max_turns: int = 10
    exclusions: str = "不討論特定廠商的產品，也不評論真實的老師或學生。"


ESSAY_OPENING = (
    "學校打算讓 AI 先替作文打分數，老師只抽查一部分。你覺得這樣可以嗎？先說說你的立場。"
)
ATTENDANCE_OPENING = (
    "學校想在教室裝鏡頭，用臉部辨識自動點名。你贊成嗎？先說說你的立場。"
)

SETUP_TOPIC = DemoTopic(
    SETUP_TOPIC_ID,
    COURSE_ID,
    "setup",
    "自駕車的責任",
    "自駕車在沒有人操作時撞傷了行人，責任應該由車主、車廠，還是寫程式的人承擔？"
    "請說明你判斷責任的標準，以及這個標準在什麼情況下會改變。",
    "一、誰能預見危險\n二、誰有能力避免事故\n三、誰從自駕車得到好處",
    "目前的自駕車分成兩種：\n\n- **需要接手**：駕駛人要隨時準備控制車子。\n"
    "- **完全自動**：在部分開放路段，車上可以沒有駕駛人。",
    "一台沒有人操作的自駕車撞傷了行人。你覺得誰該負責？先說說你的想法。",
)
OPEN_TOPIC = DemoTopic(
    OPEN_TOPIC_ID,
    COURSE_ID,
    "conversation",
    "AI 批改作文公平嗎",
    "如果 AI 批改作文比老師快，而且每次標準都一樣，學校可以讓 AI 決定作文成績嗎？"
    "請說明你認為公平的評分需要什麼條件，並考慮學生不服成績時該由誰負責解釋。",
    "一、標準一致是不是就等於公平\n二、學生有沒有權利知道理由\n三、誰要為錯誤的分數負責",
    "部分考試已經用 AI 輔助評分，再由老師複查分數差距較大的作文。",
    ESSAY_OPENING,
)
DRAFT_TOPIC = DemoTopic(
    DRAFT_TOPIC_ID,
    COURSE_ID,
    "summary",
    "校園臉部辨識點名",
    "學校可以為了節省點名時間，用臉部辨識記錄每位學生的出席嗎？"
    "請說明方便和隱私衝突時，你用什麼標準決定。",
    "一、方便能不能當作蒐集臉部資料的理由\n二、學生能不能真的拒絕\n三、有沒有傷害更小的做法",
    "臉部資料屬於生物特徵，外洩之後不能像密碼一樣更換。",
    ATTENDANCE_OPENING,
)
PUBLISHED_TOPIC = DemoTopic(
    PUBLISHED_TOPIC_ID,
    COURSE_ID,
    "summary",
    "作文分數由誰決定",
    OPEN_TOPIC.core_question,
    OPEN_TOPIC.inquiry_focus,
    OPEN_TOPIC.background_info,
    ESSAY_OPENING,
    max_turns=5,
)
KEY_TOPIC = DemoTopic(
    KEY_TOPIC_ID,
    KEY_COURSE_ID,
    "conversation",
    "該不該禁用一次性餐具",
    "為了減少垃圾，政府可以全面禁止一次性餐具嗎？請說明環境利益和個人便利該怎麼取捨。",
    "一、誰承擔禁用的成本\n二、有沒有例外",
    "一次性餐具佔外食垃圾很大的比例。",
    "如果明天起完全買不到一次性餐具，你贊成嗎？先說說你的立場。",
    age_band="university_plus",
    max_turns=15,
)
DEMO_TOPICS = (SETUP_TOPIC, OPEN_TOPIC, DRAFT_TOPIC, PUBLISHED_TOPIC, KEY_TOPIC)


# --- 對話 ---
@dataclass(frozen=True, slots=True)
class Argument:
    """學生四個回合的回答，也是報告的內容：立場、理由、檢視挑戰、回應。"""

    position: str
    reason: str
    tutor_challenge: str
    challenge: str
    response: str
    focus: str
    question: str


ESSAY_TEACHER_DECIDES = Argument(
    "我覺得不行，AI 可以先看，但最後的分數要由老師決定。",
    "因為學生不服成績的時候，要有人能說明扣分的理由，AI 說不出它為什麼這樣判斷。",
    "如果老師改到第一百篇已經很累，給分忽高忽低，這樣還比 AI 公平嗎？",
    "老師累的時候確實可能更不公平，所以不能說老師一定比較準。",
    "我修正一下：AI 先打分數，跟老師差太多的作文要重看，但解釋和負責的還是老師。",
    "把「標準一致」和「有人負責解釋」分開來看，認為公平兩者都需要。",
    "如果老師每次都直接同意 AI 的分數，還算是老師決定的嗎？",
)
ESSAY_RIGHT_TO_EXPLAIN = Argument(
    "我反對直接用 AI 的分數，老師一定要看過。",
    "因為作文有些寫法很特別，AI 沒看過類似的文章就可能給低分。",
    "老師也可能不喜歡特別的寫法，這時候有老師看過就比較公平嗎？",
    "老師也會有偏好，但是學生可以當面跟老師討論，跟 AI 沒辦法。",
    "所以我認為重點是學生要有申訴的機會，不是老師一定比較準。",
    "從「誰打分數」轉到「學生能不能申訴」，連結到知道理由的權利。",
    "申訴之後如果老師和 AI 的意見不同，要聽誰的？",
)
ESSAY_AI_DECIDES = Argument(
    "我贊成讓 AI 決定，只要標準事先公開。",
    "因為每個人都用同一套標準，不會因為老師認識誰就加分。",
    "如果公開的標準本身就對某些學生不利，每個人都一樣還算公平嗎？",
    "標準如果有問題，大家一起被不公平對待，這樣也不行。",
    "我還是贊成 AI，但標準要讓老師和學生一起檢查，每學期修正一次。",
    "主張一致的標準是公平的基礎，並補上標準本身要能被檢查。",
    "誰有資格決定評分標準要不要修改？",
)

ATTENDANCE_AGAINST = Argument(
    "我不贊成，點名用臉部辨識太超過了。",
    "因為臉部資料外洩之後沒辦法換，為了省幾分鐘不值得。",
    "如果學校保證資料只存一天就刪除，你還會反對嗎？",
    "只存一天的話風險小很多，不過我們沒辦法確認學校真的有刪。",
    "所以我還是反對，除非有學校以外的人可以檢查。",
    "用「傷害能不能復原」當作判斷標準。",
    "由誰來檢查學校，學生才會相信？",
)
ATTENDANCE_CONSENT = Argument(
    "要看學生同不同意，不能強迫。",
    "因為臉是自己的，學校應該先問過我們。",
    "如果不同意的人每天要多花十分鐘排隊簽到，這樣算是自由選擇嗎？",
    "那就不算真的自由，等於用麻煩逼大家同意。",
    "我會改成：可以用，但不同意的人要有一樣方便的做法。",
    "把「同意」說得更清楚：拒絕不能有代價，才算同意。",
    "未滿十八歲的學生可以自己同意嗎？",
)
ATTENDANCE_SUPPORT = Argument(
    "我贊成，這樣就沒有人可以代點名。",
    "因為現在代點名很多，認真來上課的人反而吃虧。",
    "用學生證感應也能減少代點名，為什麼一定要用臉？",
    "學生證可以借別人刷，不過老師抽查一下也能發現。",
    "如果抽查就夠，那臉部辨識可以只用在大考，不用每天用。",
    "從公平出發，最後把使用範圍縮小到有必要的場合。",
    "什麼樣的場合才算有必要？",
)
ATTENDANCE_ARGUMENTS = (ATTENDANCE_AGAINST, ATTENDANCE_CONSENT, ATTENDANCE_SUPPORT)

ASK_REASON = "你說了自己的立場。可以再說說為什麼會這樣想嗎？"
ASK_RESPONSE = "想過這個情況之後，你原本的想法要修改，還是可以繼續堅持？為什麼？"
CLOSING = "你把立場、理由和遇到的挑戰都說清楚了。還有想補充的地方嗎？"

# --- 英文和西班牙文翻譯（demo-en 不用呼叫 AI 就能看到翻譯後的畫面） ---
ENGLISH = {
    ESSAY_OPENING: "The school plans to let AI grade essays first, with teachers "
    "checking only some of them. Do you think this is acceptable? Start with your position.",
    ESSAY_TEACHER_DECIDES.position: "I don't think so. AI can read the essays first, "
    "but the teacher should decide the final grade.",
    ESSAY_TEACHER_DECIDES.reason: "When a student disagrees with a grade, someone has to "
    "explain why points were lost. AI cannot say why it judged that way.",
    ESSAY_TEACHER_DECIDES.challenge: "A tired teacher can indeed be less fair, so we "
    "cannot say teachers are always more accurate.",
    ESSAY_TEACHER_DECIDES.response: "Let me revise: AI grades first, and essays where the "
    "teacher strongly disagrees are read again, but the teacher still explains and is responsible.",
    ESSAY_TEACHER_DECIDES.focus: "Separates consistent standards from having someone who "
    "is responsible for explaining, and holds that fairness needs both.",
    ESSAY_TEACHER_DECIDES.question: "If the teacher always accepts the AI's grade, is it "
    "still the teacher's decision?",
}
SPANISH = {
    ESSAY_OPENING: "La escuela quiere que la IA califique primero las redacciones y que "
    "los docentes revisen solo una parte. ¿Te parece aceptable? Empieza por tu postura.",
    ESSAY_TEACHER_DECIDES.position: "Creo que no. La IA puede leer primero las "
    "redacciones, pero la nota final debe decidirla el docente.",
    ESSAY_TEACHER_DECIDES.reason: "Cuando un estudiante no está de acuerdo con su nota, "
    "alguien tiene que explicar por qué perdió puntos. La IA no puede decir por qué juzgó así.",
    ESSAY_TEACHER_DECIDES.challenge: "Es verdad que un docente cansado puede ser menos "
    "justo, así que no podemos decir que los docentes siempre acierten más.",
    ESSAY_TEACHER_DECIDES.response: "Lo corrijo: la IA califica primero y se vuelven a leer "
    "las redacciones en las que el docente discrepa mucho, pero el docente sigue "
    "explicando la nota y siendo responsable.",
    ESSAY_TEACHER_DECIDES.focus: "Distingue entre tener criterios uniformes y tener a "
    "alguien responsable de explicar, y sostiene que la justicia necesita ambas cosas.",
    ESSAY_TEACHER_DECIDES.question: "Si el docente siempre acepta la nota de la IA, "
    "¿sigue siendo una decisión del docente?",
}
TRANSLATIONS = {"en": ENGLISH, "es": SPANISH}

# --- 全班摘要 ---
SUMMARY_GUIDANCE = "請把「有條件贊成」的兩種想法合併成一組，並說明彼此的差異。"
ATTENDANCE_OVERVIEW = (
    "學校想用鏡頭和臉部辨識自動點名，每天可以省下幾分鐘。**一位同學反對**，"
    "因為臉部資料外洩之後沒辦法換，而且學生無法確認學校真的把資料刪掉。"
    "**另外兩位同學有條件贊成**：一位認為要先取得同意，不同意的人也要有一樣方便的做法；"
    "另一位想解決代點名，但想過學生證和抽查之後，認為只用在大考就夠了。"
    "三位同學都同意，方便不能是唯一的理由。"
)
ATTENDANCE_VIEWPOINT = (
    "同學的分歧不在點名重不重要，而在什麼條件下值得交出臉部資料。"
    "反對的同學看重傷害能不能復原，贊成的同學看重同意和必要性。"
)
ESSAY_OVERVIEW_1 = "多數同學認為 AI 可以協助評分，但分數要有人負責解釋。"
ESSAY_VIEWPOINT_1 = "同學大多接受 AI 先看作文，分歧在於最後由誰決定分數。"
ESSAY_OVERVIEW_2 = (
    "學校打算讓 AI 先替作文打分數，老師只抽查一部分。有兩位同學接受 AI 先看，"
    "但認為最後的分數要由老師決定，因為學生不服成績時，要有人能說明扣分的理由。"
    "一位同學擔心特別的寫法被 AI 給低分，想過老師也有偏好之後，認為重點是學生能不能申訴。"
    "另一位同學贊成讓 AI 決定，因為每個人都用同一套標準，"
    "不過標準要公開，也要讓老師和學生定期檢查。"
)
ESSAY_OVERVIEW_3 = (
    ESSAY_OVERVIEW_2 + "\n\n**下次上課討論**：標準一致和有人負責，哪一個比較重要？"
)
ESSAY_VIEWPOINT = (
    "同學都在意評分公平，但對公平的看法不同：有人看重能不能得到解釋，"
    "有人看重能不能申訴，有人看重標準是否一致。"
)
DISCUSSION_QUESTIONS = {
    DRAFT_TOPIC_ID: (
        "如果學校保證只保存一天，反對的同學會改變想法嗎？",
        "什麼樣的場合才算有必要用臉部辨識？",
    ),
    PUBLISHED_TOPIC_ID: (
        "哪一個理由最能說服跟你立場不同的人？",
        "如果老師每次都同意 AI 的分數，還算是老師決定的嗎？",
    ),
}

# --- 查詢小幫手 ---
LOOKUP_QUOTE = "老師只抽查一部分"
LOOKUP_QUESTION = "「抽查」在這段對話裡是什麼意思？"
LOOKUP_ANSWER = "抽查是只挑出其中幾份來檢查，不是每一份都看。在這裡是指老師只會重看一部分 AI 打過分數的作文。"

# Session ids used in the showcase links.
SESSION_IN_PROGRESS = demo_id(101)
SESSION_CONSENT = demo_id(102)
SESSION_LAST_TURN = demo_id(103)
SESSION_FAILED_REPORT = demo_id(104)
SESSION_ENGLISH_OPEN = demo_id(105)
SESSION_COMPLETED = demo_id(121)
SESSION_ENGLISH_REPORT = demo_id(122)
SESSION_TURN_LIMIT = demo_id(123)
SESSION_AI_DECIDES = demo_id(124)
SESSION_NO_ANSWER = demo_id(125)

# AI events with a fixed id, for the detail links.
EVENT_SERVER = demo_id(5000)
EVENT_OWN_KEY = demo_id(5001)
EVENT_EXPIRED = demo_id(5002)
