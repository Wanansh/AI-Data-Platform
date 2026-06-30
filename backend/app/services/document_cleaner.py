# -*- coding: utf-8 -*-
"""
文档清洗服务
对解析后的文本进行去噪、脱敏、格式修正
"""
import re


class DocumentCleaner:
    """文档文本清洗器"""

    # 常见页眉页脚模式
    HEADER_FOOTER_PATTERNS = [
        r"^第?\s*\d+\s*页.*$",
        r"^Page\s*\d+.*$",
        r"^[-—–]+\s*\d+\s*[-—–]+$",
        r"^\d+\s*/\s*\d+$",
        r"^.*confidential.*$",
        r"^.*版权所有.*$",
    ]

    # 敏感信息正则
    PHONE_PATTERN = re.compile(r"1[3-9]\d{9}")
    ID_CARD_PATTERN = re.compile(r"\d{6}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]")
    EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

    # table block markers (wrapped by parser for protection during cleaning)
    TABLE_START = "<!-- TABLE_START"
    TABLE_END = "<!-- TABLE_END -->"

    def clean(self, text: str) -> str:
        """执行完整清洗流程"""
        original_len = len(text)

        # 0. 保护表格块（Markdown/HTML），避免被清洗流程破坏
        text, table_blocks = self._protect_table_blocks(text)

        text = self._remove_headers_footers(text)
        print(f"[Cleaner]   去页眉页脚: {original_len} -> {len(text)} 字符")

        text = self._merge_broken_lines(text)
        print(f"[Cleaner]   合并断行: -> {len(text)} 字符")

        text = self._mask_sensitive_info(text)
        text = self._normalize_whitespace(text)
        text = self._remove_empty_lines_excess(text)

        # 还原表格块
        text = self._restore_table_blocks(text, table_blocks)

        print(f"[Cleaner]   清洗完成: {len(text)} 字符 (去除 {original_len - len(text)})")

        return text.strip()

    def _protect_table_blocks(self, text: str) -> tuple[str, dict[str, str]]:
        """提取表格块（Markdown / HTML），用占位符替换"""
        import re

        table_blocks: dict[str, str] = {}
        placeholder_idx = [0]  # 用列表以便在闭包中修改

        def _replace(m: re.Match) -> str:
            idx = placeholder_idx[0]
            placeholder_idx[0] += 1
            placeholder = f"__TABLE_BLOCK_{idx}__"
            table_blocks[placeholder] = m.group(0)
            return f"\n{placeholder}\n"

        # 匹配 TABLE_START ... TABLE_END 块（跨行）
        pattern = re.compile(
            re.escape(self.TABLE_START) + r'.*?' + re.escape(self.TABLE_END),
            re.DOTALL,
        )
        text = pattern.sub(_replace, text)

        return text, table_blocks

    def _restore_table_blocks(self, text: str, table_blocks: dict[str, str]) -> str:
        """还原被保护的 HTML 表格块"""
        for placeholder, block in table_blocks.items():
            text = text.replace(placeholder, block)
        return text

    def _remove_headers_footers(self, text: str) -> str:
        lines = text.split("\n")
        cleaned = []
        for line in lines:
            stripped = line.strip()
            is_header_footer = False
            for pattern in self.HEADER_FOOTER_PATTERNS:
                if re.match(pattern, stripped, re.IGNORECASE):
                    is_header_footer = True
                    break
            if not is_header_footer:
                cleaned.append(line)
        return "\n".join(cleaned)

    def _merge_broken_lines(self, text: str) -> str:
        """合并因 PDF 分页导致的断行（中文段落中间的换行）"""
        lines = text.split("\n")
        merged = []
        for i, line in enumerate(lines):
            if not line.strip():
                merged.append(line)
                continue
            if (
                merged
                and merged[-1].strip()
                and not merged[-1].strip().endswith(("。", "！", "？", "；", "：", ".", "!", "?", ":", ";"))
                and not line.strip().startswith(("•", "-", "—", "●", "○", "■", "□", "#", "1", "2", "3", "4", "5", "6", "7", "8", "9"))
                and len(merged[-1].strip()) > 0
                and not merged[-1].strip()[-1].isspace()
            ):
                # 前一行不以终止标点结尾且当前行不是列表项 → 合并
                merged[-1] = merged[-1].rstrip() + line.lstrip()
            else:
                merged.append(line)
        return "\n".join(merged)

    def _mask_sensitive_info(self, text: str) -> str:
        """脱敏：手机号、身份证、邮箱"""
        text = self.PHONE_PATTERN.sub(
            lambda m: m.group()[:3] + "****" + m.group()[-4:], text
        )
        text = self.ID_CARD_PATTERN.sub(
            lambda m: m.group()[:3] + "***********" + m.group()[-4:], text
        )
        text = self.EMAIL_PATTERN.sub("[email]", text)
        return text

    def _normalize_whitespace(self, text: str) -> str:
        """规范化空白字符"""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"\t", " ", text)
        text = re.sub(r" {3,}", "  ", text)
        return text

    def _remove_empty_lines_excess(self, text: str) -> str:
        """连续超过 2 个空行压缩为 2 个"""
        return re.sub(r"\n{4,}", "\n\n\n", text)
