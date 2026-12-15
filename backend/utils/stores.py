"""Use the public 7-ELEVEN pickup map. Never fall back to an old store list."""
import re
from http.client import HTTPException as HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

router = APIRouter()
MAP = "https://emap.unipcsc.com.tw/mobilemap/Address/"
CITIES = (
    "基隆市", "台北市", "新北市", "桃園市", "新竹市", "新竹縣", "苗栗縣", "台中市",
    "南投縣", "彰化縣", "雲林縣", "嘉義市", "嘉義縣", "台南市", "高雄市", "屏東縣",
    "宜蘭縣", "花蓮縣", "台東縣", "澎湖縣", "金門縣", "馬祖",
)
UNAVAILABLE = "7-ELEVEN 門市服務暫時無法查詢，請稍後重試。"
NOT_ACTIVE = "這間門市目前無法取貨，請重新選擇。"


class StoreChoice(BaseModel):
    city: str = Field(min_length=1, max_length=10)
    area: str = Field(min_length=1, max_length=30)
    road: str = Field(min_length=1, max_length=80)
    id: str = Field(pattern=r"^[0-9]{6}$")


def _read_map(**location: str) -> list[str]:
    # The public form submits these blank parameters for standard store pickup.
    form = dict(cate="", eshopid="", eshopparid="", multiple_type="", **location)
    request = Request(
        MAP + "Area.aspx",
        data=urlencode(form).encode("ascii"),
        headers={"Referer": MAP + "Default.aspx", "User-Agent": "KCG-Store-Directory/1.0"},
    )
    try:
        with urlopen(request, timeout=7) as response:
            raw = response.read(512_001)
        if len(raw) > 512_000 or b"<" in raw:
            raise ValueError("Unexpected map response")
        return [line.strip() for line in raw.decode("utf-8-sig").splitlines() if line.strip()]
    except (OSError, HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=UNAVAILABLE) from exc


def _validate_location(city: str, area: str, road: str) -> None:
    if (
        city not in CITIES or (road and not area)
        or len(area) > 30 or len(road) > 80
        or re.search(r"[\x00-\x1f<>,&=]", area + road)
    ):
        raise HTTPException(status_code=400, detail="請重新選擇縣市、鄉鎮市區和路段。")


def _active_stores(city: str, area: str, road: str) -> list[dict]:
    _validate_location(city, area, road)
    stores = {}
    for line in _read_map(city=city, area=area, road=road):
        parts = [v.strip() for v in line.split(",")]
        if len(parts) != 5:
            continue
        name, store_id, address, status, kind = parts
        if (
            status == "enable" and kind == "門市" and re.fullmatch(r"[0-9]{6}", store_id)
            and name and address
        ):
            stores[store_id] = {"value": store_id, "label": f"{name}門市 ({store_id})", "address": address}
    return list(stores.values())


@router.get("/api/stores/711")
def store_options(response: Response, city: str = "", area: str = "", road: str = ""):
    """One level of the pickup selector per request."""
    response.headers["Cache-Control"] = "no-store"
    if not city and not area and not road:
        options = [{"value": c, "label": "連江縣（馬祖）" if c == "馬祖" else c} for c in CITIES]
    else:
        _validate_location(city, area, road)
        if road:
            options = _active_stores(city, area, road)
        elif area:
            options = []
            for line in _read_map(city=city, area=area):
                parts = line.split(",")
                if len(parts) == 3 and parts[0]:
                    key, street, section = parts
                    label = street + (section + "段" if section else "")
                    options.append({"value": key, "label": label or key})
        else:
            options = [
                {"value": a, "label": a} for a in _read_map(city=city)
                if re.fullmatch(r"[\u3400-\u9fff]{1,28}[鄉鎮市區]", a)
            ]
    return {"status": "success", "data": options}


def validate_store(choice: StoreChoice) -> str:
    """Resolve the label from a fresh lookup, even when using a saved address."""
    for store in _active_stores(choice.city, choice.area, choice.road):
        if store["value"] == choice.id:
            return f"{store['label']} · {store['address']}"
    raise HTTPException(status_code=409, detail=NOT_ACTIVE)
