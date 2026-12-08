from typing import List
from pydantic import BaseModel
from langchain_core.messages import SystemMessage, HumanMessage
from . import config, prompts

class Step(BaseModel):
    id: int
    title: str
    goal: str
    check: str

class Plan(BaseModel):
    summary: str = ""
    steps: List[Step] = []

def make_plan(sheet, request: str) -> Plan:
    msgs = [SystemMessage(prompts.PLAN), HumanMessage(f"DATA SHEET:\n{sheet.model_dump_json()}\n\nUSER MESSAGE:\n{request}")]
    return config.with_fallback("planner", lambda p, mo: config.llm_for(p, mo).with_structured_output(Plan, method="function_calling").invoke(msgs), why="plan extra requirements")
