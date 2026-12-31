from django.shortcuts import render

from .bot import ask


def index(request):
    question = ""
    sql = columns = rows = error = None
    if request.method == "POST":
        question = request.POST.get("question", "").strip()[:300]
        if question:
            try:
                sql, columns, data = ask(question)
                if columns is None:
                    error = data
                else:
                    rows = data
            except Exception:
                error = "The analyst is unavailable right now. Please try again in a moment."
    return render(request, "analytics/index.html", {
        "question": question, "sql": sql, "columns": columns, "rows": rows, "error": error,
    })
