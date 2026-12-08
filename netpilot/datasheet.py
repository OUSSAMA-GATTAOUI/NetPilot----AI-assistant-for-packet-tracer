from typing import List
from pydantic import BaseModel
from langchain_core.messages import SystemMessage, HumanMessage
from . import config

class Dev(BaseModel):
    name: str
    model: str = "2911"
    modules: List[str] = []
class Lnk(BaseModel):
    a: str; a_port: str; b: str; b_port: str; cable: str = "straight"; dce: str = ""
class Addr(BaseModel):
    device: str; interface: str = ""; ip: str; mask: str; gateway: str = ""
class Test(BaseModel):
    source: str; target_ip: str
class Route(BaseModel):
    device: str; network: str; mask: str; next_hop: str
class Dyn(BaseModel):
    device: str; protocol: str; process: str = "1"; area: str = "0"; networks: List[str] = []
class Vlan(BaseModel):
    device: str; id: int; name: str = ""
class SwPort(BaseModel):
    device: str; interface: str; mode: str = "access"; vlan: int = 0
class Dhcp(BaseModel):
    device: str; pool: str; network: str; mask: str; gateway: str; dns: str = ""; excluded_from: str = ""; excluded_to: str = ""
class KV(BaseModel):
    name: str; value: str
class RecipeUse(BaseModel):
    recipe: str; device: str; params: List[KV] = []
class Question(BaseModel):
    id: str; text: str; kind: str = "theory"
class Sheet(BaseModel):
    analysis: str = ""
    is_task: bool
    reply: str = ""
    title: str = ""
    devices: List[Dev] = []
    links: List[Lnk] = []
    addressing: List[Addr] = []
    requirements: List[str] = []
    routes: List[Route] = []
    dynamic: List[Dyn] = []
    vlans: List[Vlan] = []
    ports: List[SwPort] = []
    dhcp: List[Dhcp] = []
    assumptions: List[str] = []
    routing_mode: str = ""
    recipes: List[RecipeUse] = []
    extra: List[str] = []
    tests: List[Test] = []
    questions: List[Question] = []

PROMPT = """You read a networking lab assignment (text, tables and page images) for NetPilot, an agent that builds it in Cisco Packet Tracer,
and extract an exact DATA SHEET. FIRST write `analysis`: list the subnets, what each router connects to, the cables you must infer, which ends are serial DCE,
and the next hops. Then fill the other fields consistently with it. If the user is only chatting or asking a general question, set is_task=false and answer in reply.
Otherwise is_task=true and fill:
- devices: names as the document names them. Models: switch "2960-24TT", "PC-PT", "Server-PT", "Laptop-PT". Router: if the document uses FastEthernet (Fa0/0) or Serial
  interfaces use "2811" (Fa0/0, Fa0/1 + serial module) or "1841"; if it uses GigabitEthernet use "2911". NEVER use 2911 for Fa/Serial interfaces. If the user names a model, use exactly it.
- If the document lists interfaces and IPs but not the cables, INFER the obvious cabling and list each guess in `assumptions`: every LAN = router LAN interface -> one switch -> its PCs;
  every router-to-router address pair = one cable between those interfaces (serial interfaces -> cable "serial", dce = the first router of the pair).
- links: every cable with valid ports (2811/1841: FastEthernet0/0..0/1 + Serial0/0/0..; 2911: GigabitEthernet0/0..0/2; 2960-24TT: FastEthernet0/1..24, GigabitEthernet0/1..0/2; PC-PT: FastEthernet0).
  If ports are not given, pick the first free valid ports. cable: straight (PC-switch, switch-router), cross (router-router, router-PC, switch-switch), serial (+dce). Serial ports of 2811/1841: Serial0/0/0, Serial0/0/1.
- addressing: every IP/mask/gateway (router interfaces use full names like GigabitEthernet0/0).
- requirements: short human-readable summary lines of what must be configured.
- routes: every static route (device, destination network, mask, next hop IP = address of the NEIGHBOUR router on the shared link; for a far network use the neighbour that leads toward it).
  If the TP wants static routing so every LAN reaches every other LAN, also set routing_mode="static_full".
- dynamic: OSPF/RIP/EIGRP per router with networks in CIDR form. vlans, ports (access/trunk, interface full names), dhcp pools.
- router-on-a-stick: list sub-interfaces in addressing with interface like GigabitEthernet0/0.10 (the number after the dot is the VLAN).
- recipes: for anything in the RECIPE LIST below (ACL, NAT, port security, STP, DHCP relay, SSH, HSRP, EtherChannel, ...) give recipe name, device, and its parameters as name/value pairs (lists comma-separated, subnets as CIDR).
- extra: ONLY requirements that cannot be expressed in the fields above or in a recipe (ACLs, NAT, port security, passwords, STP, ...), one per item.
- tests: connectivity tests the document asks for (source device, target IP).
- questions: every question the student must answer (id, text, kind): theory = from knowledge; observation = needs commands run in the network;
  network = about this network's design or results.
Use the images to read topology diagrams and tables. Never invent requirements that are not in the document."""

from . import recipes as _recipes
PROMPT += "\n\nRECIPE LIST (name(parameters): meaning):\n" + _recipes.catalog_text()

def extract(request, doc="", images=()):
    base = (f"DOCUMENT:\n{doc[:60000]}\n\n" if doc else "") + f"USER MESSAGE:\n{request}"
    ocr = []
    def call(p, mo):
        if images and config.supports_vision(p, mo):
            content = [{"type": "text", "text": base}] + [{"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}} for mime, b64 in images]
        else:
            text = base
            if images:
                from . import vision
                if not ocr: ocr.append(vision.figure_text(images))
                text += "\n\nTEXT FOUND INSIDE THE FIGURES (OCR, with x,y position in the picture; use positions to rebuild the topology):\n" + ocr[0]
            content = [{"type": "text", "text": text}]
        sheet = config.llm_for(p, mo).with_structured_output(Sheet, method="function_calling").invoke([SystemMessage(PROMPT), HumanMessage(content)])
        if not isinstance(sheet, Sheet):
            raise config.InvalidModelResponse("The model returned no valid data sheet.")
        return sheet
    sheet = config.with_fallback("planner", call, why="read the assignment")
    if not isinstance(sheet, Sheet):
        raise RuntimeError("The AI did not return a valid data sheet. Please try reading the assignment again.")
    return sheet

REVISE = """\nYou now MODIFY an existing data sheet. Apply ONLY the requested change and keep everything else identical (names, ports, IPs, routes).
If a device model changes keep its name and make its ports/modules valid for the new model. Changing a link to serial means: cable "serial", Serial ports, dce set, addressing interfaces renamed.
Return the complete updated sheet with is_task=true."""

def revise(old, instruction):
    msgs = [SystemMessage(PROMPT + REVISE), HumanMessage(f"CURRENT SHEET:\n{old.model_dump_json()}\n\nCHANGE REQUEST:\n{instruction}")]
    return config.with_fallback("planner", lambda p, mo: config.llm_for(p, mo).with_structured_output(Sheet, method="function_calling").invoke(msgs), why="work out your change")

def describe(s, pos, warns=()):
    L = [f"Data sheet: {s.title or 'assignment'}", f"Devices ({len(s.devices)}): " + ", ".join(f"{d.name} [{d.model}]" for d in s.devices),
         f"Links ({len(s.links)}):"] + [f"  {l.a} {l.a_port} <-> {l.b} {l.b_port} ({l.cable})" for l in s.links]
    L += ["Addressing:"] + [f"  {a.device} {a.interface} {a.ip} {a.mask} {a.gateway}".rstrip() for a in s.addressing]
    L += ["Static routes:"] + [f"  {r.device}: {r.network} {r.mask} via {r.next_hop}" for r in s.routes]
    L += ["Dynamic routing:"] + [f"  {d.device}: {d.protocol} {d.process} {','.join(d.networks)}" for d in s.dynamic]
    L += ["VLANs: " + ", ".join(f"{v.device}:{v.id}{'('+v.name+')' if v.name else ''}" for v in s.vlans)] if s.vlans else []
    L += ["DHCP: " + ", ".join(f"{p.device}:{p.pool}" for p in s.dhcp)] if s.dhcp else []
    L += ["Assumptions (check them): " + "; ".join(s.assumptions)] if s.assumptions else []
    L += ["Recipes: " + "; ".join(f"{u.recipe}@{u.device}" for u in s.recipes)] if s.recipes else []
    L += ["Needs the AI agent (extra): " + "; ".join(s.extra)] if s.extra else []
    L += ["Tests:"] + [f"  {t.source} -> {t.target_ip}" for t in s.tests] + [f"Questions: {len(s.questions)}"]
    L += ["Auto-corrected: " + "; ".join(warns)] if warns else []
    L += ["Layout: " + ", ".join(f"{n}({x},{y})" for n, (x, y) in pos.items())]
    return "\n".join(L)
