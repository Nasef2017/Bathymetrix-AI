"""Measured project work ledger; never invent timings for earlier versions."""
import json,uuid
from pathlib import Path
from .providers import json_atomic

def duration_text(seconds):
    seconds=max(0,int(round(seconds)));minutes,seconds=divmod(seconds,60)
    return f"{minutes:02d}:{seconds:02d}"

def read_ledger(project):
    path=Path(project)/"process-timings.json"
    if not path.exists():return {"schema":1,"coverage":"Only operations recorded since0.9.4;earlier work unknown","operations":[]}
    record=json.loads(path.read_text(encoding="utf-8"))
    if record.get("schema")!=1:raise ValueError("Unsupported timing ledger")
    return record

def totals(record):
    from datetime import datetime
    groups={};intervals=[]
    for row in record["operations"]:
        if row.get("reset_ids"):continue
        groups[row["step"]]=groups.get(row["step"],0.0)+row["duration_seconds"]
        intervals.append((datetime.fromisoformat(row["started_at"]).timestamp(),datetime.fromisoformat(row["ended_at"]).timestamp()))
    active=0.0;start=end=None
    for left,right in sorted(intervals):
        if start is None:start,end=left,right
        elif left<=end:end=max(end,right)
        else:active+=max(0,end-start);start,end=left,right
    if start is not None:active+=max(0,end-start)
    return {"steps":groups,"work_seconds":sum(groups.values()),"active_wall_seconds":active}

def record_operation(project,event,*,step,operation):
    record=read_ledger(project)
    row={"id":uuid.uuid4().hex,**event,"step":str(step),"operation":operation}
    record["operations"].append(row);record["totals"]=totals(record)
    json_atomic(Path(project)/"process-timings.json",record)
    return record
