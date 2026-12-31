import logging

from django.db import DatabaseError, connection
from django.shortcuts import render

logger = logging.getLogger(__name__)


def search(request):
    q = request.GET.get("q", "").strip()
    columns, rows, error = [], [], None

    sql = (
        "SELECT id, name, category, price FROM catalog_product "
        f"WHERE name LIKE '%{q}%' ORDER BY name"
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
    except DatabaseError:
        logger.exception("Product search failed")
        error = "Search failed. Please try different words."

    return render(request, "catalog/search.html", {
        "q": q,
        "columns": columns,
        "rows": rows,
        "error": error,
    })
