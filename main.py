from typing import List

from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import sessionmaker, declarative_base, Session
from datetime import datetime
import random


# НАСТРОЙКА БАЗА ДАННЫХ

DATABASE_URL = "sqlite:///./crm.db"

engine = create_engine(
    DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


# МОДЕЛЬ ОПЕРАТОРА (ТАБЛИЦА)

class Operator(Base):
    __tablename__ = "operators"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    limit = Column(Integer, default=10)  # сколько лидов модель может вести

# МОДЕЛЬ ЛИДА (ТАБЛИЦА)

class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
    external_id = Column(String, unique=True, nullable=False)

# МОДЕЛЬ ИСТОЧНИКА (ТАБЛИЦА)

class Source(Base):
    __tablename__ = "sources"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False)

# МОДЕЛЬ НАСТРОЕК РАСПРЕДЕЛЕНИЯ


class OperatorSourceConfig(Base):
    __tablename__ = "operator_source_config"

    id = Column(Integer, primary_key=True, index=True)
    source_id = Column(Integer, ForeignKey("sources.id"), nullable=False)
    operator_id = Column(Integer, ForeignKey("operators.id"), nullable=False)
    weight = Column(Integer, default=1) # вес для выбора оператора


# МОДЕЛЬ ОБРАЩЕНИЯ (ТАБЛИЦА)

class Contact(Base):
    __tablename__ = "contacts"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id"), nullable=False)
    source_id = Column(Integer, ForeignKey("sources.id"), nullable=False)
    operator_id = Column(Integer, ForeignKey("operators.id"), nullable=True)
    message = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

# Создаём все таблицы
Base.metadata.create_all(bind=engine)


#Pydantic-схемы (для запросов/ответов)

class OperatorCreate(BaseModel):
    name: str
    limit: int = 10
    is_active: bool = True


class OperatorRead(BaseModel):
    id: int
    name: str
    limit: int
    is_active: bool

    class Config:
        orm_mode = True 

class LeadCreate(BaseModel):
    external_id: str


class LeadRead(BaseModel):
    id: int
    external_id: str

    class Config:
        orm_mode = True

class SourceCreate(BaseModel):
    name: str

class SourceRead(BaseModel):
    id: int
    name: str

    class Config:
        orm_mode = True

class ConfigCreate(BaseModel):
    source_id: int
    operator_id: int
    weight: int


class ConfigRead(BaseModel):
    id: int
    source_id: int
    operator_id: int
    weight: int

    class Config:
        orm_mode = True

class ContactCreate(BaseModel):
    external_id: str   # внешний ID лида
    source_id: int     # ID источника
    message: str | None = None  # сообщение от лида


class ContactRead(BaseModel):
    id: int
    lead_id: int
    source_id: int
    operator_id: int | None
    message: str | None
    is_active: bool

    class Config:
        orm_mode = True


# FastAPI и зависимость для работы с БД

app = FastAPI()


# ЛОГИКА ВЫБОРА ОПЕРАТОРА 

def choose_operator_for_source(db: Session, source_id: int):
    """
    Выбираем оператора для источника:
    - только активные операторы
    - у кого текущая нагрузка < лимита
    - учитываем weight в OperatorSourceConfig
    """
    
    configs = db.query(OperatorSourceConfig).filter(
        OperatorSourceConfig.source_id == source_id
    ).all()

    if not configs:
        return None  # нет настроек для этого источника

    eligible = []  # (operator, weight)

    for cfg in configs:
        
        operator = db.query(Operator).filter(
            Operator.id == cfg.operator_id,
            Operator.is_active == True
        ).first()

        if not operator:
            continue

        
        active_count = db.query(Contact).filter(
            Contact.operator_id == operator.id,
            Contact.is_active == True
        ).count()

        if active_count < operator.limit:
            eligible.append((operator, cfg.weight))

    if not eligible:
        return None

    operators, weights = zip(*eligible)
    
    chosen = random.choices(operators, weights=weights, k=1)[0]
    return chosen


def get_db():
    """Каждому запросу выдаём сессию БД и потом закрываем её."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ENDPOINTS ДЛЯ ОБРАЩЕНИЙ

@app.post("/contacts", response_model=ContactRead)
def create_contact(contact_in: ContactCreate, db: Session = Depends(get_db)):
    """
    1) Находим или создаём лида по external_id
    2) Выбираем оператора по настройкам и весам
    3) Создаём обращение
    """
    # 1. Лид
    lead = db.query(Lead).filter(Lead.external_id == contact_in.external_id).first()
    if not lead:
        lead = Lead(external_id=contact_in.external_id)
        db.add(lead)
        db.commit()
        db.refresh(lead)

    # 2. Оператор
    operator = choose_operator_for_source(db, contact_in.source_id)

    # 3. Обращение
    db_contact = Contact(
        lead_id=lead.id,
        source_id=contact_in.source_id,
        operator_id=operator.id if operator else None,
        message=contact_in.message,
        is_active=True,
    )
    db.add(db_contact)
    db.commit()
    db.refresh(db_contact)
    return db_contact


@app.get("/contacts", response_model=List[ContactRead])
def list_contacts(db: Session = Depends(get_db)):
    """Список всех обращений."""
    return db.query(Contact).all()

# ПРОСТЫЕ ТЕСТОВЫЕ ENDPOINTS

@app.get("/")
def read_root():
    return {"message": "Сервер работает!"}


@app.get("/ping")
def ping():
    return {"status": "ok"}

# ENDPOINT ДЛЯ ИСТОЧНИКОВ

@app.post("/sources", response_model=SourceRead)
def create_source(source: SourceCreate, db: Session = Depends(get_db)):
    """Создать источник (бота)."""
    existing = db.query(Source).filter(Source.name == source.name).first()
    if existing:
        raise HTTPException(status_code=400, detail="Source already exists")

    db_source = Source(name=source.name)
    db.add(db_source)
    db.commit()
    db.refresh(db_source)
    return db_source


@app.get("/sources", response_model=List[SourceRead])
def list_sources(db: Session = Depends(get_db)):
    """Список источников."""
    return db.query(Source).all()


# ENDPOINT ДЛЯ ОПЕРАТОРОВ

@app.post("/operators", response_model=OperatorRead)
def create_operator(operator: OperatorCreate, db: Session = Depends(get_db)):
    """Создать оператора."""
    db_operator = Operator(
        name=operator.name,
        limit=operator.limit,
        is_active=operator.is_active,
    )
    db.add(db_operator)
    db.commit()
    db.refresh(db_operator)
    return db_operator


@app.get("/operators", response_model=List[OperatorRead])
def list_operators(db: Session = Depends(get_db)):
    """Получить список всех операторов."""
    operators = db.query(Operator).all()
    return operators

# ENDPOINT ДЛЯ ЛИДОВ

@app.post("/leads", response_model=LeadRead)
def create_lead(lead: LeadCreate, db: Session = Depends(get_db)):
    """Создать лида (если external_id уникальный)."""
    existing_lead = db.query(Lead).filter(Lead.external_id == lead.external_id).first()
    if existing_lead:
        raise HTTPException(status_code=400, detail="Lead already exists")

    db_lead = Lead(external_id=lead.external_id)
    db.add(db_lead)
    db.commit()
    db.refresh(db_lead)
    return db_lead


@app.get("/leads", response_model=List[LeadRead])
def list_leads(db: Session = Depends(get_db)):
    """Список всех лидов."""
    leads = db.query(Lead).all()
    return leads

# ENDPOINT ДЛЯ НАСТРОЕК РАСПРЕДЕЛЕНИЯ

@app.post("/configs", response_model=ConfigRead)
def create_config(cfg: ConfigCreate, db: Session = Depends(get_db)):
    """Назначить оператору вес для конкретного источника."""
    db_cfg = OperatorSourceConfig(
        source_id=cfg.source_id,
        operator_id=cfg.operator_id,
        weight=cfg.weight
    )
    db.add(db_cfg)
    db.commit()
    db.refresh(db_cfg)
    return db_cfg


@app.get("/configs", response_model=List[ConfigRead])
def list_configs(db: Session = Depends(get_db)):
    """Посмотреть все настройки распределения."""
    return db.query(OperatorSourceConfig).all()
