// Seed data for the dev-only mock API. Not part of production builds (see plugins/api.ts).

export interface MockFixOption {
  diff: string
  correct: boolean
  why: string
}

export interface MockFix {
  prompt: string
  explanation: string
  options: MockFixOption[]
}

export interface MockQuestion {
  prompt: string
  answers: string[]
  formatHint: string
  /** Optional hint for this question. */
  hint?: string
}

export interface MockStage {
  key: string
  title: string
  hint: string
  /** Flag captures by the other (fake) teams. */
  seedSolves: number
  questions: MockQuestion[]
  fixes: MockFix[]
}

export interface MockCommit {
  hash: string
  author: string
  date: string
  message: string
  diff: string
}

export interface MockAdvisory {
  id: string
  package: string
  severity: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
  affected: string
  fixed: string
  title: string
  published: string
  body: string
}

export interface MockLab {
  slug: string
  number: number
  title: string
  category: string
  tag: string
  difficulty: string
  format: 'GUIDED' | 'CHAINED'
  lifetimeMinutes: number
  description: string
  solution: string
  sourceFiles: { path: string; content: string; language: string }[]
  stages: MockStage[]
  /** lab.toml [[commits]], newest first (commit viewer). */
  commits?: MockCommit[]
  /** lab.toml [[advisories]] (advisory viewer). */
  advisories?: MockAdvisory[]
}

const PRICE_TAG_VIEWS = `from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from .models import Order, Product


def index(request):
    products = Product.objects.order_by("price")
    return render(request, "shop/index.html", {"products": products, "balance": request.session.get("balance", 50)})


def buy(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    price = int(request.POST.get("price", product.price))
    balance = request.session.get("balance", 50)
    if price > balance:
        messages.error(request, "Not enough credit.")
        return redirect("index")
    request.session["balance"] = balance - price
    order = Order.objects.create(product=product, paid=price)
    return render(request, "shop/receipt.html", {"order": order})
`

const PRICE_TAG_MODELS = `from django.db import models


class Product(models.Model):
    name = models.CharField(max_length=100)
    price = models.PositiveIntegerField()
    secret = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return self.name


class Order(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    paid = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
`

const PRICE_TAG_TEMPLATE = `{% extends "shop/base.html" %}
{% block content %}
<h1>Shop</h1>
<p>Your credit: {{ balance }} coins</p>
<ul class="products">
  {% for product in products %}
  <li>
    <form method="post" action="{% url 'buy' product.pk %}">
      {% csrf_token %}
      <span>{{ product.name }}</span>
      <input type="hidden" name="price" value="{{ product.price }}">
      <button type="submit">Buy for {{ product.price }}</button>
    </form>
  </li>
  {% endfor %}
</ul>
{% endblock %}
`

const priceTag: MockLab = {
  slug: 'price-tag',
  number: 1,
  title: 'Price tag',
  category: 'Design and error handling',
  tag: 'Trusting client input',
  difficulty: 'easy',
  format: 'GUIDED',
  lifetimeMinutes: 15,
  description: `A small shop sells stickers, mugs and **one flag**. You start with 50 coins; the flag costs 1000.

Read the source of the checkout, then buy the flag item. Your instance is your own: nothing you do affects other teams.

- The shop runs at the link in the instance panel.
- The developer console is allowed.

<script>alert('this raw HTML is escaped, not run')</script>`,
  solution: `The view reads the price from the hidden \`price\` form field:

\`\`\`python
price = int(request.POST.get("price", product.price))
\`\`\`

Change the field to \`0\` in the developer tools (or send the POST yourself) and the flag item is yours. **Fix:** look the price up on the server (\`product.price\`) and never accept it from the client.`,
  sourceFiles: [
    { path: 'shop/views.py', content: PRICE_TAG_VIEWS, language: 'python' },
    { path: 'shop/models.py', content: PRICE_TAG_MODELS, language: 'python' },
    { path: 'shop/templates/shop/index.html', content: PRICE_TAG_TEMPLATE, language: 'django' },
  ],
  stages: [
    {
      key: 'main',
      title: 'Buy the flag',
      hint: 'Look at what the checkout form sends, and which of those values the server believes.',
      seedSolves: 2,
      questions: [
        {
          prompt: 'Which form field does the server read the price from?',
          answers: ['price'],
          formatHint: 'A field name',
          hint: 'Read the buy form in the page source.',
        },
        {
          prompt: 'Which view function handles the purchase?',
          answers: ['buy'],
          formatHint: 'A function name, no parentheses',
        },
        {
          prompt: 'How many coins does a new session start with?',
          answers: ['50'],
          formatHint: 'A number',
        },
      ],
      fixes: [
        {
          prompt: 'Which change fixes the bug?',
          explanation:
            'The price must come from the server-side record. Hiding or validating the client value still lets the client choose what it pays.',
          options: [
            {
              diff: `--- a/shop/views.py
+++ b/shop/views.py
@@ -12,7 +12,7 @@ def index(request):
 def buy(request, product_id):
     product = get_object_or_404(Product, pk=product_id)
-    price = int(request.POST.get("price", product.price))
+    price = product.price
     balance = request.session.get("balance", 50)
     if price > balance:`,
              correct: true,
              why: 'The server uses its own price; the form value is ignored.',
            },
            {
              diff: `--- a/shop/views.py
+++ b/shop/views.py
@@ -13,6 +13,8 @@ def buy(request, product_id):
     product = get_object_or_404(Product, pk=product_id)
     price = int(request.POST.get("price", product.price))
+    if price < 0:
+        return redirect("index")
     balance = request.session.get("balance", 50)`,
              correct: false,
              why: 'A price of 0 (or 1) is still accepted, so the flag item stays cheap.',
            },
            {
              diff: `--- a/shop/templates/shop/index.html
+++ b/shop/templates/shop/index.html
@@ -9,7 +9,7 @@
       {% csrf_token %}
       <span>{{ product.name }}</span>
-      <input type="hidden" name="price" value="{{ product.price }}">
+      <input type="hidden" name="price" value="{{ product.price }}" readonly>
       <button type="submit">Buy for {{ product.price }}</button>`,
              correct: false,
              why: 'readonly is a browser hint; anyone can edit the request.',
            },
            {
              diff: `--- a/shop/views.py
+++ b/shop/views.py
@@ -13,7 +13,10 @@ def buy(request, product_id):
     product = get_object_or_404(Product, pk=product_id)
-    price = int(request.POST.get("price", product.price))
+    try:
+        price = int(request.POST["price"])
+    except (KeyError, ValueError):
+        return redirect("index")
     balance = request.session.get("balance", 50)`,
              correct: false,
              why: 'Stricter parsing, but the client still chooses the price.',
            },
          ],
        },
      ],
    },
  ],
}

function genericGuided(
  slug: string,
  number: number,
  title: string,
  category: string,
  tag: string,
  difficulty: string,
  seedSolves: number,
): MockLab {
  const view = slug.replace(/-/g, '_')
  return {
    slug,
    number,
    title,
    category,
    tag,
    difficulty,
    format: 'GUIDED',
    lifetimeMinutes: 15,
    description: `A small Django app. Read the source, find a way to the flag on **your own instance**, then answer the questions.

The flag looks like \`FLAG{...}\`.`,
    solution: `Mock solution for *${title}*: the real walkthrough comes from \`lab.toml\`.`,
    sourceFiles: [
      {
        path: `${view}/views.py`,
        language: 'python',
        content: `from django.http import HttpResponse
from django.shortcuts import render


def ${view}_view(request):
    value = request.GET.get("q", "")
    return render(request, "${view}/index.html", {"value": value})
`,
      },
      {
        path: `${view}/urls.py`,
        language: 'python',
        content: `from django.urls import path

from . import views

urlpatterns = [path("", views.${view}_view, name="index")]
`,
      },
    ],
    stages: [
      {
        key: 'main',
        title: 'Get the flag',
        hint: 'Start from the view that reads the request.',
        seedSolves,
        questions: [
          {
            prompt: 'Which view function reads the request parameter?',
            answers: [`${view}_view`],
            formatHint: 'A function name, no parentheses',
          },
          {
            prompt: 'Which query parameter does it read?',
            answers: ['q'],
            formatHint: 'A parameter name',
          },
          {
            prompt: 'Which HTTP status code does the page return for a missing object?',
            answers: ['404'],
            formatHint: 'A number',
          },
        ],
        fixes: [genericFix(view)],
      },
    ],
  }
}

function genericFix(view: string): MockFix {
  const base = `--- a/${view}/views.py
+++ b/${view}/views.py
@@ -5,3 +5,3 @@
 def ${view}_view(request):`
  return {
    prompt: 'Which change fixes the bug?',
    explanation: 'Mock explanation: the correct change validates the input on the server.',
    options: [
      {
        diff: `${base}
-    value = request.GET.get("q", "")
+    value = validate(request.GET.get("q", ""))`,
        correct: true,
        why: 'Validates on the server before use.',
      },
      {
        diff: `${base}
-    value = request.GET.get("q", "")
+    value = request.GET.get("q", "").strip()`,
        correct: false,
        why: 'Whitespace is not the problem.',
      },
      {
        diff: `${base}
-    value = request.GET.get("q", "")
+    value = request.GET.get("q", "")[:50]`,
        correct: false,
        why: 'A shorter payload is still a payload.',
      },
      {
        diff: `${base}
-    value = request.GET.get("q", "")
+    value = request.GET.get("q", "")  # TODO: validate`,
        correct: false,
        why: 'A comment changes nothing.',
      },
    ],
  }
}

const helpdesk: MockLab = {
  slug: 'helpdesk',
  number: 23,
  title: 'Helpdesk',
  category: 'Chained labs',
  tag: 'From a log line to admin',
  difficulty: 'hard',
  format: 'CHAINED',
  lifetimeMinutes: 30,
  description: `A customer helpdesk. Each stage has its own flag; later stages build on earlier ones.

Your instance keeps its state for 30 minutes, so **extend it** before it expires.`,
  solution: 'Mock solution for the Helpdesk chain.',
  sourceFiles: [
    {
      path: 'helpdesk/views.py',
      language: 'python',
      content: `from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from .models import Ticket


@login_required
def ticket(request, pk):
    ticket = get_object_or_404(Ticket, pk=pk)
    return render(request, "helpdesk/ticket.html", {"ticket": ticket})
`,
    },
  ],
  stages: [
    {
      key: 'login',
      title: 'Log in as a customer',
      hint: 'Some logs say more than they should.',
      seedSolves: 1,
      questions: [],
      fixes: [genericFix('logs')],
    },
    {
      key: 'staff_ticket',
      title: 'Read a staff ticket',
      hint: 'Ticket ids are sequential.',
      seedSolves: 0,
      questions: [],
      fixes: [genericFix('tickets')],
    },
    {
      key: 'admin',
      title: 'Become admin',
      hint: 'Look at every field the profile form accepts.',
      seedSolves: 0,
      questions: [],
      fixes: [genericFix('profile')],
    },
  ],
}

/** Sample commit history (helpdesk), including hostile text that must render as text. */
const HELPDESK_COMMITS: MockCommit[] = [
  {
    hash: '9f3c2ab41d0e5f6a7b8c9d0e1f2a3b4c5d6e7f80',
    author: 'Dana Reyes <dana@shop.test>',
    date: '2026-03-02T09:14:00+00:00',
    message: 'Load the signing key from settings\n\nThe hard-coded key is gone from the code.',
    diff: `--- a/helpdesk/settings.py
+++ b/helpdesk/settings.py
@@ -18,4 +18,4 @@
 DEBUG = False
 ALLOWED_HOSTS = ["*"]
-SECRET_KEY = "helpdesk-dev-key-2026"
+SECRET_KEY = os.environ["HELPDESK_SECRET_KEY"]
 SESSION_COOKIE_NAME = "helpdesk_session"`,
  },
  {
    hash: '4e1d0c7',
    author: 'Sam Ito <sam@shop.test>',
    date: '2026-02-27T16:40:05+00:00',
    message: 'Log reset tokens <img src=x onerror=alert(1)>',
    diff: `--- a/tickets/views.py
+++ b/tickets/views.py
@@ -40,6 +40,7 @@ def reset_password(request):
     user = get_object_or_404(User, email=request.POST["email"])
     token = default_token_generator.make_token(user)
+    log.info("reset token for %s: %s", user.email, token)
     send_reset_mail(user, token)
     return redirect("done")`,
  },
  {
    hash: 'a07b3e9',
    author: 'Dana Reyes <dana@shop.test>',
    date: '2026-02-20T11:02:41+00:00',
    message: 'Initial import',
    diff: `--- /dev/null
+++ b/tickets/urls.py
@@ -0,0 +1,6 @@
+from django.urls import path
+
+from . import views
+
+urlpatterns = [path("reset/", views.reset_password, name="reset")]
+`,
  },
]

const HELPDESK_ADVISORIES: MockAdvisory[] = [
  {
    id: 'ACME-2026-0007',
    package: 'acme-auth',
    severity: 'HIGH',
    affected: '<1.4.2',
    fixed: '1.4.2',
    title: 'Authentication bypass in token check',
    published: '2026-02-10',
    body: `A crafted token skips the **signature** check in \`acme_auth.verify()\`.

Upgrade to 1.4.2. <script>alert(document.cookie)</script>`,
  },
  {
    id: 'ACME-2026-0011',
    package: 'acme-markdown',
    severity: 'LOW',
    affected: '>=2.0.0, <2.0.3',
    fixed: '2.0.3',
    title: 'Slow rendering of deeply nested lists',
    published: '2026-03-01',
    body: 'Nested lists render in quadratic time. See [the changelog](https://example.test/changelog).',
  },
]

export const MOCK_LABS: MockLab[] = [
  priceTag,
  {
    ...genericGuided(
      'remember-me',
      21,
      'Remember me',
      'Integrity and logging',
      'Cookies the server trusts',
      'easy',
      3,
    ),
    advisories: [
      {
        id: 'PYSEC-2026-0042',
        package: 'django-remember',
        severity: 'CRITICAL',
        affected: '<=0.9.1',
        fixed: '0.9.2',
        title: 'Remember-me cookies signed with a constant key',
        published: '2026-01-15',
        body: 'Versions up to 0.9.1 sign the cookie with a key that ships in the package.\n\n- Rotate `SECRET_KEY`\n- Upgrade',
      },
    ],
  },
  genericGuided('notes', 2, 'Notes', 'Access control', 'Whose note is it?', 'easy', 4),
  genericGuided('downloads', 7, 'Downloads', 'Injection', 'Files on demand', 'easy', 1),
  genericGuided('audit-log', 22, 'Audit log', 'Integrity and logging', 'Logs', 'easy', 0),
  genericGuided('sign-up', 4, 'Sign up', 'Access control', 'Registration form', 'easy', 2),
  genericGuided(
    'fail-open',
    10,
    'Fail open',
    'Design and error handling',
    'Error handling',
    'easy',
    1,
  ),
  genericGuided('graph', 12, 'Graph', 'GraphQL', 'A public API', 'medium', 0),
  genericGuided('link-preview', 3, 'Link preview', 'Access control', 'Fetching URLs', 'medium', 0),
  genericGuided('search', 6, 'Search', 'Injection', 'Finding products', 'medium', 0),
  { ...helpdesk, commits: HELPDESK_COMMITS, advisories: HELPDESK_ADVISORIES },
]

export interface MockTeam {
  id: number
  name: string
  joinCode: string
  score: number
  flags: number
  fixes: number
  hints: number
  /** Minutes before page load of the last flag capture; null when none. */
  lastFlagMinutesAgo: number | null
  createdMinutesAgo: number
}

/** The other (fake) teams. Ids 3 (DEMO42) and 7 (a created team) belong to the viewer. */
export const OTHER_TEAMS: MockTeam[] = [
  {
    id: 1,
    name: 'Null Pointers',
    joinCode: 'NP4X7Q',
    score: 1240,
    flags: 3,
    fixes: 2,
    hints: 1,
    lastFlagMinutesAgo: 4,
    createdMinutesAgo: 41,
  },
  {
    id: 2,
    name: 'Root Cause',
    joinCode: 'RC9K2M',
    score: 980,
    flags: 2,
    fixes: 2,
    hints: 0,
    lastFlagMinutesAgo: 9,
    createdMinutesAgo: 40,
  },
  {
    id: 4,
    name: 'Off By One',
    joinCode: 'OB1Z8T',
    score: 980,
    flags: 2,
    fixes: 2,
    hints: 2,
    lastFlagMinutesAgo: 6,
    createdMinutesAgo: 38,
  },
  {
    id: 5,
    name: 'Patch Tuesday',
    joinCode: 'PT5W3R',
    score: 420,
    flags: 1,
    fixes: 0,
    hints: 1,
    lastFlagMinutesAgo: 17,
    createdMinutesAgo: 37,
  },
  {
    id: 6,
    name: '<img src=x onerror=alert(1)>',
    joinCode: 'XS6S6S',
    score: 150,
    flags: 0,
    fixes: 1,
    hints: 0,
    lastFlagMinutesAgo: null,
    createdMinutesAgo: 35,
  },
  {
    id: 8,
    name: 'A team name that is exactly forty chars!',
    joinCode: 'LN8G4H',
    score: 0,
    flags: 0,
    fixes: 0,
    hints: 0,
    lastFlagMinutesAgo: null,
    createdMinutesAgo: 12,
  },
]

/** Instances other teams run, for the Control page. */
export const OTHER_INSTANCES = [
  { labSlug: 'price-tag', teamId: 1, port: 20004, minutesLeft: 11 },
  { labSlug: 'notes', teamId: 1, port: 20011, minutesLeft: 3 },
  { labSlug: 'remember-me', teamId: 2, port: 20017, minutesLeft: 14 },
  { labSlug: 'notes', teamId: 6, port: 20023, minutesLeft: 8 },
]

/** Seed wrong answers: [taskId, answer, count]. */
export const SEED_WRONG_ANSWERS: [string, string, number][] = [
  ['price-tag:main:q0', 'amount', 7],
  ['price-tag:main:q0', 'product_price', 4],
  ['price-tag:main:q1', '/buy/', 5],
  ['price-tag:main:q2', '50.00', 3],
  ['notes:main:q0', 'view_note', 6],
  ['notes:main:q1', 'id', 4],
  ['remember-me:main:q2', '403', 3],
  ['notes:main:q1', '<script>alert(document.cookie)</script>', 2],
  [
    'downloads:main:q0',
    'open(os.path.join(settings.MEDIA_ROOT, request.GET["file"])).read() # path traversal here',
    1,
  ],
]

/** Seed copied flags: [lab, stage, submitted by team id, owner team id, minutes ago]. */
export const SEED_FOREIGN_FLAGS: [string, string, number, number, number][] = [
  ['price-tag', 'main', 6, 1, 7],
  ['notes', 'main', 5, 2, 15],
]

export function mockFlag(slug: string, stageKey: string): string {
  return `FLAG{mock-${slug}-${stageKey}}`
}
