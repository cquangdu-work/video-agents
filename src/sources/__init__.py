"""Các module lấy ý tưởng thô. Mỗi module trả về list[dict] cùng một dạng:
    {"title": ..., "summary": ..., "url": ..., "source": ..., "lang": ...}
"""
from .rss import fetch_rss_sources
from .arxiv import fetch_arxiv
from .reddit import fetch_reddit
from .worldbank import fetch_worldbank
from .kosis import fetch_kosis
from .owid import fetch_owid
from .gso import fetch_gso
from .grdp import fetch_grdp
from .paired import fetch_paired


def fetch_all(cfg: dict) -> list:
    """Gom ý tưởng thô từ mọi nguồn trong config. Nguồn nào lỗi thì bỏ qua, không sập."""
    items = []
    items += fetch_rss_sources(cfg["sources"].get("rss", []))
    items += fetch_arxiv(cfg["sources"].get("arxiv", {}))
    items += fetch_reddit(cfg["sources"].get("reddit", {}))
    # World Bank để CUỐI: main lấy 60 ý tưởng thô mới nhất, nguồn này ít bài nên phải nằm
    # trong nhóm mới nhất kẻo bị 150 bài tin tức đẩy ra ngoài.
    items += fetch_worldbank(cfg["sources"].get("worldbank", {}))
    items += fetch_kosis(cfg["sources"].get("kosis", {}))     # cần KOSIS_API_KEY, không có thì bỏ qua
    items += fetch_owid(cfg["sources"].get("owid", {}))       # chủ đề thế giới, ngoài Việt–Hàn
    items += fetch_paired(cfg["sources"].get("paired", {}))   # câu chuyện 2 chiều (ghép cặp 2 chỉ số -> biểu đồ scatter)
    items += fetch_gso(cfg["sources"].get("gso", {}))         # Cục Thống kê: bản đồ 34 tỉnh (kênh Việt)
    items += fetch_grdp(cfg["sources"].get("grdp", {}))       # "một tỉnh ngang cả một nước" (GRDP so GDP các nước)
    # Số MỚI NHẤT của nước người xem (KOSIS / Cục Thống kê) khi World Bank / OWID còn chậm một năm (04/12/2026)
    from .national import refresh
    refresh(items, cfg["sources"].get("national") or {})
    return items
