# -*- coding: utf-8 -*-
"""
文档解析服务
- PDF: pymupdf4llm（生成 Markdown，表格/排版优秀）
- Word/PPT/TXT 等: unstructured
"""
import hashlib
import os
import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class DocumentResult:
    """文档解析结果"""
    content: str
    metadata: dict = field(default_factory=dict)
    source_type: str = ""
    file_hash: str = ""
    filename: str = ""
    file_size: int = 0


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc", ".pptx", ".ppt", ".txt", ".md", ".html", ".htm", ".csv", ".xlsx"}


def compute_file_hash(file_path: str) -> str:
    """计算文件 MD5"""
    h = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def is_supported_file(file_path: str) -> bool:
    ext = os.path.splitext(file_path)[1].lower()
    return ext in SUPPORTED_EXTENSIONS


class DocumentParser:
    """统一文档解析器"""

    def parse(self, file_path: str) -> DocumentResult:
        """解析文件，返回结构化结果"""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")

        ext = os.path.splitext(file_path)[1].lower()
        filename = os.path.basename(file_path)
        file_size = os.path.getsize(file_path)

        print(f"[Parser] -- 开始解析: {filename}")
        print(f"[Parser]    格式: {ext} | 大小: {self._fmt_size(file_size)}")

        file_hash = compute_file_hash(file_path)
        print(f"[Parser]    MD5: {file_hash}")

        source_type_map = {
            ".pdf": "pdf", ".docx": "docx", ".doc": "docx",
            ".pptx": "pptx", ".ppt": "pptx",
            ".txt": "txt", ".md": "txt",
            ".html": "html", ".htm": "html",
            ".csv": "csv", ".xlsx": "xlsx",
        }
        source_type = source_type_map.get(ext, "unknown")

        # PDF 用 pymupdf4llm（输出 Markdown，表格/排版优秀）
        if ext == ".pdf":
            content, metadata = self._parse_pdf_with_pymupdf(file_path)
        else:
            content, metadata = self._parse_with_unstructured(file_path)

        char_count = len(content)
        print(f"[Parser]    解析完成: {char_count} 字符")
        if metadata.get("table_count"):
            print(f"[Parser]    表格: {metadata['table_count']} 个")
        if metadata.get("page_count"):
            print(f"[Parser]    页数: {metadata['page_count']}")
        print(f"[Parser] -- 解析结束: {filename}")

        return DocumentResult(
            content=content,
            metadata=metadata,
            source_type=source_type,
            file_hash=file_hash,
            filename=filename,
            file_size=file_size,
        )

    # ========== PDF: pymupdf4llm ==========

    @staticmethod
    def _disable_layout():
        """临时切到 legacy 管道，返回原始 _use_layout 值用于恢复。"""
        import pymupdf4llm
        prev = pymupdf4llm._use_layout
        pymupdf4llm._use_layout = False
        return prev

    @staticmethod
    def _restore_layout(prev: bool):
        import pymupdf4llm
        pymupdf4llm._use_layout = prev

    def _parse_pdf_with_pymupdf(self, file_path: str) -> tuple[str, dict]:
        """
        使用 pymupdf4llm 解析 PDF，输出 Markdown。
        四层回退策略，确保任何 PDF 都能至少提取纯文本。
        """
        import pymupdf4llm

        print(f"[Parser]    引擎: pymupdf4llm")

        md_text: str | None = None
        strategy_used: str = ""

        # ---- 策略 1: layout 模式 ----
        try:
            md_text = pymupdf4llm.to_markdown(
                file_path,
                force_text=True,
                write_images=False,
                embed_images=False,
                use_ocr=False,         # 关闭 OCR：非扫描件无需 OCR，避免 onnxruntime 开销/错误
                show_progress=False,
            )
            if not md_text:
                md_text = None  # 返回空字符串视为失败
            else:
                strategy_used = "layout"
        except Exception as e1:
            print(f"[Parser]    策略1 layout 失败: {e1}")

        # ---- 策略 2: legacy + 表格检测 ----
        if md_text is None:
            layout_prev = None
            try:
                layout_prev = self._disable_layout()
                md_text = pymupdf4llm.to_markdown(
                    file_path,
                    table_strategy="lines_strict",
                    force_text=True,
                    write_images=False,
                    show_progress=False,
                )
                if md_text:
                    strategy_used = "legacy+table"
                else:
                    md_text = None
            except Exception as e2:
                print(f"[Parser]    策略2 legacy+table 失败: {e2}")
                md_text = None
            finally:
                if layout_prev is not None:
                    self._restore_layout(layout_prev)

        # ---- 策略 3: legacy 纯文本（不检测表格）----
        if md_text is None:
            layout_prev = None
            try:
                layout_prev = self._disable_layout()
                md_text = pymupdf4llm.to_markdown(
                    file_path,
                    force_text=True,
                    write_images=False,
                    show_progress=False,
                )
                if md_text:
                    strategy_used = "legacy"
                else:
                    md_text = None
            except Exception as e3:
                print(f"[Parser]    策略3 legacy 失败: {e3}")
                md_text = None
            finally:
                if layout_prev is not None:
                    self._restore_layout(layout_prev)

        # ---- 策略 4: 纯 pymupdf 逐页提取（最可靠兜底）----
        if md_text is None:
            try:
                import pymupdf
                pages_text: list[str] = []
                with pymupdf.open(file_path) as doc:
                    for page in doc:
                        t = page.get_text()
                        if t.strip():
                            pages_text.append(t)
                md_text = "\n\n".join(pages_text)
                if md_text:
                    strategy_used = "pymupdf-raw"
            except Exception as e4:
                print(f"[Parser]    策略4 pymupdf-raw 失败: {e4}")
                md_text = None

        if not md_text:
            raise RuntimeError(
                "所有 PDF 解析策略均失败，请检查文件是否损坏或受密码保护"
            )

        print(f"[Parser]    策略={strategy_used}, {len(md_text)} 字符")

        # 统计页数
        page_count = 0
        try:
            import pymupdf
            with pymupdf.open(file_path) as doc:
                page_count = len(doc)
        except Exception:
            pass

        # 统计表格数量 & 包裹表格块（仅 pymupdf4llm 输出支持 Markdown 表格）
        table_count = 0
        if strategy_used != "pymupdf-raw":
            table_separator_pattern = re.compile(r'^\s*\|[\s\-:|]+\|\s*$', re.MULTILINE)
            table_count = len(table_separator_pattern.findall(md_text))
            md_text = self._wrap_markdown_tables(md_text)

        metadata: dict = {
            "page_count": page_count,
            "parser": "pymupdf4llm",
            "strategy": strategy_used,
        }
        if table_count:
            metadata["table_count"] = table_count

        return md_text, metadata

    @staticmethod
    def _wrap_markdown_tables(text: str) -> str:
        """将 Markdown 表格块包裹在 <!-- TABLE_START/END --> 中，便于清洗流程保护。"""
        lines = text.split("\n")
        result: list[str] = []
        i = 0

        while i < len(lines):
            line = lines[i]

            is_separator = bool(re.match(r'^\s*\|[\s\-:|]+\|\s*$', line))

            if is_separator and i > 0 and i + 1 < len(lines):
                prev_line = lines[i - 1]
                if re.match(r'^\s*\|', prev_line) and not re.match(r'^\s*\|[\s\-:|]+\|\s*$', prev_line):
                    if result and result[-1] == prev_line:
                        result.pop()

                    table_end = i + 1
                    while table_end < len(lines):
                        if re.match(r'^\s*\|', lines[table_end]) and not re.match(r'^\s*\|[\s\-:|]+\|\s*$', lines[table_end]):
                            table_end += 1
                        elif lines[table_end].strip() == "":
                            table_end += 1
                            break
                        else:
                            break

                    result.append("<!-- TABLE_START -->")

                    sep = lines[i]
                    fixed_sep = re.sub(r':-{1,2}:', ':---:', sep)
                    fixed_sep = re.sub(r'-{1,2}(?![:\-])', '---', fixed_sep)

                    result.append(prev_line)
                    result.append(fixed_sep)
                    for j in range(i + 1, table_end):
                        result.append(lines[j])

                    result.append("<!-- TABLE_END -->")
                    i = table_end
                    continue

            result.append(line)
            i += 1

        return "\n".join(result)

    # ========== 其他格式: unstructured ==========

    def _parse_with_unstructured(self, file_path: str) -> tuple[str, dict]:
        """使用 unstructured 解析非 PDF 文档（Word / PPT / TXT / HTML / CSV）"""
        from unstructured.partition.auto import partition

        elements = partition(filename=file_path)

        text_parts = []
        element_types = {}
        table_count = 0

        for el in elements:
            el_type = type(el).__name__
            element_types[el_type] = element_types.get(el_type, 0) + 1

            if el_type == "Table":
                html = getattr(el, "metadata", None) and getattr(el.metadata, "text_as_html", None)
                if html:
                    text_parts.append(f"<!-- TABLE_START -->\n{html}\n<!-- TABLE_END -->")
                    table_count += 1
                else:
                    text = str(el).strip()
                    if text:
                        text_parts.append(text)
            else:
                text = str(el).strip()
                if text:
                    text_parts.append(text)

        metadata = {
            "element_count": len(elements),
            "element_types": element_types,
            "parser": "unstructured",
        }

        if table_count:
            metadata["table_count"] = table_count

        if elements and hasattr(elements[0], "metadata"):
            doc_meta = elements[0].metadata
            if hasattr(doc_meta, "page_number"):
                last_page = max(
                    (el.metadata.page_number for el in elements
                     if hasattr(el.metadata, "page_number") and el.metadata.page_number),
                    default=0
                )
                metadata["page_count"] = last_page

        return "\n\n".join(text_parts), metadata

    @staticmethod
    def _fmt_size(size: int) -> str:
        if size < 1024:
            return f"{size} B"
        elif size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        else:
            return f"{size / (1024*1024):.1f} MB"
