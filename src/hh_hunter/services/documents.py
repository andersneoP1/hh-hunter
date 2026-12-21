from pathlib import Path
from zipfile import ZipFile

from ..api.transport import Problem
from ..models import Resume, Template, Vacancy


def import_text(file: Path):
    if file.stat().st_size > 15 * 1024**2:
        raise Problem("Допускаются файлы до 15 МБ")
    try:
        if file.suffix.lower() == ".docx":
            from docx import Document

            with ZipFile(file) as z:
                if sum(i.file_size for i in z.infolist()) > 60 * 1024**2:
                    raise Problem("Файл DOCX слишком большой")
            doc = Document(str(file))
            text = "\n".join(
                [p.text for p in doc.paragraphs]
                + [c.text for t in doc.tables for row in t.rows for c in row.cells]
            )
        elif file.suffix.lower() == ".pdf":
            from pypdf import PdfReader

            pdf = PdfReader(file)
            text = "\n".join(p.extract_text() for p in pdf.pages[:40])
        elif file.suffix.lower() == ".txt":
            try:
                text = file.read_text("utf-8-sig")
            except UnicodeDecodeError:
                text = file.read_text("cp1251")
        else:
            raise Problem("Поддерживаются TXT, PDF, DOCX")
    except Problem:
        raise
    except Exception:
        raise Problem("Не удалось прочитать документ. Проверьте формат и защиту файла") from None
    if not text.strip():
        raise Problem("Нет текста. Для сканов предварительно распознайте текст")
    return text.strip()[:200000]


def prepare_letter(t: Template, v: Vacancy, r: Resume | None, ai=None) -> str:
    if t.mode == "Без письма":
        return ""
    if t.mode == "ИИ":
        if ai is None:
            raise Problem("Для этого шаблона нужен Ollama")
        letter = ai.write(v, r, t)
    elif t.mode == "Текст":
        letter = t.text
    else:
        import re

        values = {
            **t.variables,
            "vacancy": v.title,
            "company": v.company,
            "name": r.candidate if r else "",
            "skills": r.skills if r else "",
            "experience": r.experience if r else "",
            "role": r.role if r else "",
        }

        def replace(m):
            value = values.get(m.group(1))
            if not value:
                raise Problem("Не задана переменная письма " + m.group(0))
            return value

        letter = re.sub(r"\{([\w-]+)\}", replace, t.text)
        if re.search(r"\{[^{}]+\}", letter):
            raise Problem("Проверьте синтаксис переменных письма")
    if not letter.strip():
        raise Problem("Пустое письмо. Заполните шаблон")
    if any(w.casefold() in letter.casefold() for w in t.forbidden) or any(
        w.casefold() not in letter.casefold() for w in t.required
    ):
        raise Problem("Письмо не прошло проверку фраз")
    return letter
