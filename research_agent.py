import anthropic
import json
import re
import os
from datetime import datetime
from ddgs import DDGS
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.rule import Rule
from rich import box
from rich.table import Table

console = Console()
client = anthropic.Anthropic()

def call_claude(system, user, max_tokens=2048):
    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}]
    )
    return response.content[0].text

def step1_break_into_subquestions(question):
    console.print("\n[bold]Step 1/5[/bold] — Breaking into sub-questions...")
    system = """You are a research strategist. Break any research question into focused sub-questions.
Return ONLY a JSON array of 5 sub-questions, no other text.
Example: ["Sub-question 1?", "Sub-question 2?"]"""

    user = f"""Break this research question into 5 focused sub-questions that together will fully answer it:

{question}

Each sub-question should:
- Cover a distinct angle
- Be specific and searchable
- Together give a complete picture

Return ONLY the JSON array."""

    result = call_claude(system, user)
    try:
        cleaned = result.strip()
        if "```" in cleaned:
            cleaned = re.sub(r"```(?:json)?", "", cleaned).strip()
        questions = json.loads(cleaned)
        console.print(f"  [green]✓[/green] Generated {len(questions)} sub-questions")
        for i, q in enumerate(questions):
            console.print(f"    [dim]{i+1}. {q}[/dim]")
        return questions
    except:
        lines = [l.strip().lstrip("0123456789.-) ") for l in result.strip().split("\n") if l.strip() and "?" in l]
        return lines[:5]

def search_web(query, max_results=4):
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
            return results
    except Exception as e:
        console.print(f"  [yellow]Search error: {e}[/yellow]")
        return []

def summarise_search_results(sub_question, results):
    if not results:
        return "No results found for this sub-question."

    results_text = ""
    for i, r in enumerate(results):
        results_text += f"\nSource {i+1}: {r.get('title', 'No title')}\n"
        results_text += f"URL: {r.get('href', 'No URL')}\n"
        results_text += f"Content: {r.get('body', 'No content')}\n"

    system = """You are a research analyst. Summarise web search results into clear, factual findings.
Be specific — include actual facts, numbers, and details from the sources.
Do not pad with vague statements."""

    user = f"""Sub-question: {sub_question}

Search results:
{results_text}

Write a concise but thorough summary (150-200 words) of what these sources say about this sub-question.
Include specific facts and cite which source number supports each key point."""

    return call_claude(system, user, max_tokens=512)

def step2_research_subquestions(sub_questions):
    console.print("\n[bold]Step 2/5[/bold] — Researching each sub-question...")
    findings = []

    for i, question in enumerate(sub_questions):
        console.print(f"\n  [cyan]Sub-question {i+1}/{len(sub_questions)}:[/cyan] {question[:60]}...")

        console.print(f"  [dim]Searching the web...[/dim]", end=" ")
        results = search_web(question)
        console.print(f"[green]{len(results)} results found[/green]")

        sources = [{"title": r.get("title", ""), "url": r.get("href", "")} for r in results]

        console.print(f"  [dim]Summarising findings...[/dim]", end=" ")
        summary = summarise_search_results(question, results)
        console.print("[green]done[/green]")

        findings.append({
            "question": question,
            "summary": summary,
            "sources": sources
        })

    console.print(f"\n  [green]✓[/green] Researched all {len(sub_questions)} sub-questions")
    return findings

def step3_identify_conflicts(question, findings):
    console.print("\n[bold]Step 3/5[/bold] — Checking for conflicting viewpoints...")

    findings_text = "\n\n".join([
        f"Sub-question: {f['question']}\nFindings: {f['summary']}"
        for f in findings
    ])

    system = """You are a critical analyst. Identify genuine conflicts or disagreements in research findings.
If there are no real conflicts, say so briefly. Don't invent conflicts that aren't there."""

    user = f"""Research question: {question}

Findings from research:
{findings_text}

Identify any conflicting viewpoints, contradictions, or areas of genuine debate in these findings.
If sources largely agree, state that clearly in 2-3 sentences."""

    result = call_claude(system, user, max_tokens=512)
    console.print("  [green]✓[/green] Conflict analysis complete")
    return result

def step4_synthesise_report(question, findings, conflicts):
    console.print("\n[bold]Step 4/5[/bold] — Synthesising research report...")

    findings_text = "\n\n".join([
        f"Sub-question: {f['question']}\nFindings: {f['summary']}"
        for f in findings
    ])

    system = """You are a senior research analyst writing professional research reports.
Write with authority, clarity, and precision.
Every claim should be grounded in the research findings provided.
Do not make up facts not present in the findings."""

    user = f"""Write a comprehensive research report answering this question:

{question}

Based on these research findings:
{findings_text}

Conflicting viewpoints:
{conflicts}

Structure the report as:
## Executive Summary
(5 sentences capturing the key answer and most important findings)

## Key Findings

### [Sub-question 1 as a section header]
(2-3 paragraphs based on findings)

### [Sub-question 2 as a section header]
(2-3 paragraphs)

... (repeat for all sub-questions)

## Areas of Debate
(Based on the conflicts identified)

## Conclusions & Recommendations
(3-5 actionable takeaways)

Write in a professional but readable tone. Be specific and cite facts from the research."""

    result = call_claude(system, user, max_tokens=3000)
    console.print("  [green]✓[/green] Report synthesised")
    return result

def step5_save_report(question, report, findings):
    console.print("\n[bold]Step 5/5[/bold] — Saving report...")

    all_sources = []
    for f in findings:
        for s in f["sources"]:
            if s["url"] and s["url"] not in [x["url"] for x in all_sources]:
                all_sources.append(s)

    sources_md = "\n".join([
        f"- [{s['title'] or s['url']}]({s['url']})"
        for s in all_sources if s["url"]
    ])

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    full_report = f"""# Research Report: {question}

*Generated: {timestamp} | Sources: {len(all_sources)}*

---

{report}

---

## Sources

{sources_md}
"""

    filename = re.sub(r"[^a-z0-9]+", "_", question.lower())[:40] + "_report.md"
    with open(filename, "w") as f:
        f.write(full_report)

    console.print(f"  [green]✓[/green] Report saved to [bold]{filename}[/bold]")
    return filename, all_sources

def run_research_agent(question):
    console.print()
    console.rule("[bold]Autonomous Research Agent[/bold]")
    console.print(f"[dim]Question:[/dim] [bold]{question}[/bold]")
    console.print(f"[dim]This will make ~12 Claude calls and search the web. Give it a minute.[/dim]\n")

    sub_questions = step1_break_into_subquestions(question)
    findings = step2_research_subquestions(sub_questions)
    conflicts = step3_identify_conflicts(question, findings)
    report = step4_synthesise_report(question, findings, conflicts)
    filename, sources = step5_save_report(question, report, findings)

    console.print()
    console.rule("[bold]Results[/bold]")
    console.print()

    preview = report[:600] + "\n\n[dim]... (full report saved to file)[/dim]"
    console.print(Panel(preview, title="[bold]Report Preview[/bold]", border_style="green", padding=(1, 2)))

    console.print()
    table = Table(box=box.SIMPLE, show_header=True, header_style="dim")
    table.add_column("Source")
    table.add_column("URL")
    for s in sources[:8]:
        table.add_row(
            (s["title"] or "No title")[:40],
            (s["url"] or "")[:50]
        )
    console.print(table)

    console.print(f"\n[green]Full report saved to:[/green] [bold]{filename}[/bold]")
    console.print(f"[dim]Sub-questions researched: {len(sub_questions)} | Sources found: {len(sources)}[/dim]\n")

if __name__ == "__main__":
    console.print()
    console.rule("[bold]AI Research Agent[/bold]")
    console.print("[dim]Ask any question — I'll search the web and write a research report[/dim]\n")

    examples = [
        "What are the best practices for building RAG systems in 2025?",
        "How are AI agents being used in enterprise software today?",
        "What is the current state of electric vehicle adoption in India?",
        "How does sleep deprivation affect cognitive performance?",
    ]
    console.print("[dim]Example questions:[/dim]")
    for e in examples:
        console.print(f"  [dim]→ {e}[/dim]")
    console.print()

    question = Prompt.ask("[bold]Your research question[/bold]")
    if question.strip():
        run_research_agent(question.strip())