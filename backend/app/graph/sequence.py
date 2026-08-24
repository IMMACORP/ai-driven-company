"""Follow-up sequence definition ([09-engagement-engine §A]).

P1 hardcode `default_4touch`; Phase sau cho phép cấu hình qua /settings/sequences.
Mỗi step có delay (từ touch trước) + góc tiếp cận khác nhau (không lặp nội dung).
"""

from __future__ import annotations

SEQUENCE_ID = "default_4touch"
MAX_TOUCHES = 4

# step → (delay_days từ touch trước, angle)
STEPS: dict[int, dict] = {
    1: {"delay_days": 0, "angle": "pain chính + 無償PoC"},
    2: {"delay_days": 3, "angle": "social proof / ROI số cụ thể"},
    3: {"delay_days": 7, "angle": "câu hỏi ngắn / hạ rào cản (15分オンライン)"},
    4: {"delay_days": 14, "angle": "break-up mail lịch sự (đóng vòng)"},
}


def angle_for(step: int) -> str:
    return STEPS.get(step, {}).get("angle", "")


def delay_days_to(step: int) -> int:
    """Số ngày chờ trước khi gửi touch `step`."""
    return STEPS.get(step, {}).get("delay_days", 7)
