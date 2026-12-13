"""Public content pages, plus the files AdSense and search engines look for."""
import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response

from . import config

# path -> (template, page title, description, may show ads)
PAGES = {
    "/about": ("about.html", "About", "What Shortsmith is and how it approaches AI video.", True),
    "/how-it-works": ("how.html", "How it works", "From a topic to a finished vertical video.", True),
    "/faq": ("faq.html", "Questions and answers", "Costs, uploads, scheduling and accounts.", True),
    "/guides": ("guides.html", "Guides", "Practical advice for making better Shorts.", True),
    "/guides/write-a-hook": ("guide_hook.html", "How to write a hook for a Short",
                             "Opening lines that give people a reason to keep watching.", True),
    "/guides/check-ai-facts": ("guide_facts.html", "How to fact-check an AI script",
                               "A routine for catching invented claims before you publish.", True),
    "/guides/schedule-shorts": ("guide_schedule.html", "Planning and scheduling Shorts",
                                "Build a small queue you can keep up with.", True),
    "/contact": ("contact.html", "Contact", "How to reach us.", False),
    "/privacy": ("privacy.html", "Privacy policy", "What we store, cookies and ads.", False),
    "/terms": ("terms.html", "Terms of use", "The rules for using Shortsmith.", False),
    "/disclaimer": ("disclaimer.html", "Disclaimer", "Limits of AI-generated content.", False),
}

router = APIRouter()


def publisher_id() -> str:
    match = re.fullmatch(r"(?:ca-)?(pub-\d{10,20})", config.ADSENSE_CLIENT)
    return match.group(1) if match else ""


@router.get("/ads.txt", response_class=PlainTextResponse)
def ads_txt():
    if not publisher_id():
        raise HTTPException(404)
    return f"google.com, {publisher_id()}, DIRECT, f08c47fec0942fa0\n"


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    return ("User-agent: *\nDisallow: /videos\nDisallow: /settings\n"
            f"Sitemap: {config.BASE_URL}/sitemap.xml\n")


@router.get("/sitemap.xml")
def sitemap():
    urls = "".join(f"<url><loc>{config.BASE_URL}{p}</loc></url>" for p in ["/", *PAGES])
    return Response('<?xml version="1.0" encoding="UTF-8"?>'
                    f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
                    media_type="application/xml")


def register(app, render):
    def make(template, title, description, ads):
        def view(request: Request):
            return render(request, template, title=title, description=description, ads=ads,
                          email=config.CONTACT_EMAIL)
        return view

    for path, spec in PAGES.items():
        app.get(path)(make(*spec))
    app.include_router(router)
