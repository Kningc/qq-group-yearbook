"""The four letters the AI may give a member. They describe a manner of chatting, for fun."""

from __future__ import annotations

#: One letter of every pair, in this order.
MBTI_AXES = (("E", "I"), ("S", "N"), ("T", "F"), ("J", "P"))
MBTI_NAMES = {
    "E": "外向",
    "I": "内向",
    "S": "实感",
    "N": "直觉",
    "T": "思考",
    "F": "情感",
    "J": "判断",
    "P": "感知",
}
MBTI_DISCLAIMER = "依据群聊内容推断，仅供娱乐，不是心理测评。"
