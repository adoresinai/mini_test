# Mini CRM Test Task

## Запуск проекта

1. Активировать виртуальное окружение:

```
venv\Scripts\activate
```

2. Установить зависимости:

```
pip install fastapi "uvicorn[standard]" sqlalchemy
```

3. Запуск сервера:

```
uvicorn main:app --reload
```

Документация API:  
http://127.0.0.1:8000/docs

## Что реализовано

- Operators — операторы
- Leads — клиенты (лиды)
- Sources — источники (боты)
- OperatorSourceConfig — веса операторов для источника
- Contacts — обращения

## Логика распределения операторов

1. Лид ищется по `external_id`. Если нет — создаётся.
2. По `source_id` выбираются операторы, привязанные к этому источнику.
3. Исключаются операторы:
   - неактивные,
   - у которых превышен лимит обращений.
4. Выбор выполняется с учётом веса (`weight`) через random.choices.
5. Если подходящего оператора нет — обращение создаётся без оператора.

## ENDPOINTS

### Operators
- `POST /operators`
- `GET /operators`

### Leads
- `POST /leads`
- `GET /leads`

### Sources
- `POST /sources`
- `GET /sources`

### Configs
- `POST /configs`
- `GET /configs`

### Contacts
- `POST /contacts`
- `GET /contacts`
