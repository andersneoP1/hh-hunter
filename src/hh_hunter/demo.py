from datetime import UTC, datetime, timedelta

from .models import Vacancy

# Fictional, deliberately diverse data. Never mix with production vacancies.
DATA = [
    (
        "Аналитик данных",
        "Орбита",
        "Москва",
        150,
        210,
        "Из дома",
        "SQL,Python,Power BI",
        "Исследовать поведение покупателей, находить точки роста и проверять гипотезы. Готовить отчёты для продуктовой команды.",
    ),
    (
        "Python-разработчик",
        "Маяк Лаб",
        "Казань",
        180,
        250,
        "Из дома",
        "Python,FastAPI,PostgreSQL",
        "Развивать сервисы на Python. Писать тесты и участвовать в ревью. Знание SQL обязательно.",
    ),
    (
        "Дизайнер продукта",
        "Клевер",
        "Санкт-Петербург",
        130,
        170,
        "Гибрид",
        "Figma,UX,UI",
        "Проектировать интерфейсы для малого бизнеса, проводить исследования и развивать дизайн-систему.",
    ),
    (
        "Системный аналитик",
        "Атлас Демо",
        "Москва",
        160,
        None,
        "Гибрид",
        "SQL,UML,REST",
        "Собирать требования к интеграциям, описывать API и проектировать схемы данных.",
    ),
    (
        "Менеджер по продажам",
        "Старт Пример",
        "Омск",
        60,
        110,
        "На месте работодателя",
        "CRM,Продажи",
        "Активные продажи и холодные звонки. Обязательные командировки по региону.",
    ),
    (
        "Инженер по тестированию",
        "Волна Демо",
        "Томск",
        None,
        None,
        "Из дома",
        "Python,pytest,Git",
        "Автоматизировать тесты веб-сервисов. Готовить отчёты о найденных ошибках.",
    ),
    (
        "Бизнес-аналитик",
        "Контур Пример",
        "Казань",
        95,
        145,
        "На месте работодателя",
        "Excel,SQL,BPMN",
        "Описывать процессы в BPMN. Холодные звонки и продажи не входят в обязанности.",
    ),
    (
        "Разработчик интерфейсов",
        "Маяк Лаб",
        "Екатеринбург",
        140,
        210,
        "Из дома",
        "TypeScript,React,Git",
        "Создавать интерфейсы личного кабинета, работать с доступностью и скоростью загрузки.",
    ),
]


def samples(p):
    for i, (name, company, city, lo, hi, fmt, skills, text) in enumerate(DATA):
        if p.queries and not any(
            q.casefold() in " ".join((name, skills, text)).casefold() for q in p.queries
        ):
            continue
        yield Vacancy(
            id=f"demo-{i + 1}",
            title=name,
            company=company,
            city=city,
            formats=[fmt],
            employer="demo-" + str([t[1] for t in DATA].index(company) + 1),
            low=lo * 1000 if lo else None,
            high=hi * 1000 if hi else None,
            gross=False,
            currency="RUR",
            experience="От 1 года до 3 лет" if i % 2 == 0 else "От 3 до 6 лет",
            employment=["Полная занятость"],
            schedules=["Полный день"],
            published=datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
            - timedelta(hours=i * 8 + 1),
            description=text,
            requirement="Опыт работы с " + skills.replace(",", ", ") + ".",
            skills=skills.split(","),
            test=i == 5,
        )
