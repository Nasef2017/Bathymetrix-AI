"""Measured work-unit progress without timer-based estimates."""
import math

def report(log,completed=None,total=None,label=""):
    callback=getattr(log,"progress",None)
    if callback:
        valid=total is not None and total>0 and completed is not None and math.isfinite(completed) and math.isfinite(total)
        callback({"percent":max(0,min(100,100*completed/total)) if valid else None,"label":label})

class SliceLog:
    def __init__(self,log,start,end):self.log=log;self.start=start;self.end=end
    def __call__(self,message):self.log(message)
    def progress(self,data):
        callback=getattr(self.log,"progress",None)
        if callback:
            value=data.get("percent")
            callback({**data,"percent":None if value is None else self.start+(self.end-self.start)*value/100})
