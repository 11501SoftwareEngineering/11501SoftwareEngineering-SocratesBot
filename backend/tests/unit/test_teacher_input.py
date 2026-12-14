from app.services.teacher_input import topic_issue


def test_short_recognizable_topic_is_accepted() -> None:
    assert topic_issue("校園午餐的食物浪費") is None
    assert topic_issue("Food waste") is None
    assert topic_issue("?????") == "unreadable"


def test_keyboard_runs_and_repeated_filler_are_refused() -> None:
    assert topic_issue("asdfghjkl asdfghjkl asdfghjkl") == "unreadable"
    assert topic_issue("qwertyuiop qwertyuiop qwertyuiop") == "unreadable"
    assert topic_issue("ab" * 15) == "unreadable"


def test_ordinary_topics_and_injection_discussions_pass() -> None:
    assert topic_issue("比較兩位作者對於誰應該做決定的不同主張與理由") is None
    assert topic_issue("Compare two accounts of who should decide in class.") is None
    assert (
        topic_issue("討論提示注入本身是否應該被允許並說明學生如何判斷 AI 的指令")
        is None
    )
