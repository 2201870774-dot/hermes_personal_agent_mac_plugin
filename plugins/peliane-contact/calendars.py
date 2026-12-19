"""Local EventKit reader and pinned, read-only Microsoft Graph calendar view."""
import asyncio
from datetime import datetime,timezone
import json
import os
import subprocess
import tempfile
from .inbox import DAY,iso,binary,hashed,VERSION


def calendar_app_path(home):
    """Prefer hidden ~/.hermes/helpers/PelianeCalendar.app, fallback to legacy ~/Applications."""
    preferred = home / ".hermes/helpers/PelianeCalendar.app"
    if preferred.exists() and not preferred.is_symlink():
        return preferred
    return home / "Applications/PelianeCalendar.app"


def apple(home):
    with tempfile.NamedTemporaryFile() as handle:
        subprocess.run(["/usr/bin/open","-W","-n","-g","--stdout",handle.name,
            str(calendar_app_path(home)),"--args","--read"],
            check=True,timeout=12,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        data=json.load(handle)
    if data["status"] not in ("ok","empty"):
        raise PermissionError("eventkit")
    return data["items"]


def utc(field):
    stamp=datetime.fromisoformat(field["dateTime"])
    if stamp.tzinfo is None:
        if field.get("timeZone") not in ("UTC","Etc/UTC"):
            raise ValueError("zone")
        stamp=stamp.replace(tzinfo=timezone.utc)
    return stamp.timestamp()


def graph_event(e):
    if (e.get("isCancelled") or e.get("isAllDay") or e.get("showAs") in ("free","workingElsewhere")
        or (e.get("responseStatus") or {}).get("response")=="declined"):
        return None
    visible=e.get("sensitivity")=="normal"
    return dict(title=(e.get("subject") or "") if visible else "",uid=e.get("iCalUId") or "",
                start=utc(e["start"]),end=utc(e["end"]))


async def outlook(account,ts):
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    server=StdioServerParameters(command="/opt/homebrew/bin/node",args=[str(binary()),"--preset","calendar",
                 "--read-only","--allowed-scopes","User.Read Calendars.Read"])
    with open(os.devnull,"w") as dev:
        async with stdio_client(server,errlog=dev) as (r,w),ClientSession(r,w) as session:
            if (await session.initialize()).server_info.version!=VERSION:
                raise ValueError("version")
            async def call(method,args):
                res=await session.call_tool(method,args)
                if res.is_error:
                    raise ValueError("calendar")
                return json.loads(res.content[0].text)
            login=await call("verify-login",{})
            if not login.get("success") or hashed(login["userData"]["userPrincipalName"].casefold())!=account:
                raise ValueError("account")
            accounts=(await call("list-accounts",{}))["accounts"]
            if len(accounts)!=1 or hashed(accounts[0]["email"].casefold())!=account:
                raise ValueError("account")
            result=await call("get-calendar-view",dict(startDateTime=iso(ts-DAY),endDateTime=iso(ts+7*DAY),
                timezone="UTC",fetchAllPages=True,top=200,
                select=["id","iCalUId","start","end","subject","responseStatus","showAs","isCancelled","isAllDay","sensitivity"]))
            if result.get("@odata.nextLink"):
                raise ValueError("page")
            return [row for e in result["value"] if (row:=graph_event(e))]


async def read(home,account,ts,apple_on,outlook_on):
    async def fetch(name):
        try:
            if name=="Apple":
                items=await asyncio.to_thread(apple,home)
            else:
                items=await asyncio.wait_for(outlook(account,ts),18)
            return name,items
        except Exception:
            return name,None
    return dict(await asyncio.gather(*(fetch(k) for k,v in (("Apple",apple_on),("Outlook",outlook_on)) if v)))
