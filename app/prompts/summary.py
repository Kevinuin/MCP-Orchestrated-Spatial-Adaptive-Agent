"""Conversation summarisation prompt."""

SUMMARY_SYSTEM = """把空间政策问答对话压成简短摘要，保留：用户问题、涉及的政策/地块、得到的结论与未解决点。只输出 JSON。"""

SUMMARY_USER = """历史：
{history}

输出 JSON：
{{"summary":"..."}}
"""
