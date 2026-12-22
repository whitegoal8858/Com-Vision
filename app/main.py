import argparse
import sys
import time
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from config.settings import settings
from app.agent.orchestrator import AgentOrchestrator
from app.agent.state import AgentStatus
from app.logging.logger import logger
from app.providers import get_llm_provider

# Ensure UTF-8 output on Windows consoles
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

console = Console(highlight=False)


def print_banner():
    banner = (
        "[bold cyan]AI COMPUTER-USE AGENT FOR WINDOWS[/bold cyan]\n"
        "[dim]Observe -> Reason -> Act -> Verify -> Recover[/dim]\n"
        "[green]Real Windows Desktop Automation with Smooth Human-Like Mouse & Kill Switch[/green]"
    )
    console.print(Panel(banner, border_style="cyan"))


def run_cli_task(goal: str, provider_name: str):
    print_banner()
    console.print(f"[bold yellow]Initiating Task:[/bold yellow] [white]{goal}[/white]")
    console.print(f"[bold yellow]Active Provider:[/bold yellow] [green]{provider_name}[/green]\n")

    provider = get_llm_provider(provider_name)
    orchestrator = AgentOrchestrator(provider)

    try:
        # Run synchronously in CLI mode
        state = orchestrator.start_task(goal, run_in_background=False)

        console.print("\n" + "=" * 50)
        if state.status == AgentStatus.COMPLETED:
            console.print(f"[bold green][SUCCESS] TASK COMPLETED![/bold green]")
            console.print(f"[white]Result: {state.final_result}[/white]")
        else:
            console.print(f"[bold red][FAILED] Task ended with status: {state.status.value}[/bold red]")
            if state.final_result:
                console.print(f"[yellow]Reason: {state.final_result}[/yellow]")

        # Print steps table
        table = Table(title="Execution Steps Summary")
        table.add_column("Step #", justify="center", style="cyan")
        table.add_column("Action", style="magenta")
        table.add_column("Target", style="yellow")
        table.add_column("Verified", justify="center", style="green")

        for s in state.step_history:
            table.add_row(
                str(s.step_number),
                s.action.action_type.value,
                s.action.target or "N/A",
                "[YES]" if s.verified else "[NO]",
            )
        console.print(table)

    except KeyboardInterrupt:
        console.print("\n[bold red]Emergency Stop requested by user (Ctrl+C).[/bold red]")
        orchestrator.stop()
    except Exception as e:
        console.print(f"\n[bold red]Fatal execution error: {e}[/bold red]")
        orchestrator.stop()


def run_web_dashboard(host: str, port: int):
    print_banner()
    console.print(f"[bold green]Starting Live Web Dashboard on http://{host}:{port}[/bold green]")
    console.print("[dim]Press Ctrl+C to stop the dashboard server.[/dim]\n")
    uvicorn.run("app.ui.dashboard:app", host=host, port=port, reload=False, log_level="warning")


def main():
    parser = argparse.ArgumentParser(description="Production-Quality AI Computer-Use Agent for Windows")
    parser.add_argument("--goal", type=str, help="Goal/task to execute on the desktop")
    parser.add_argument("--provider", type=str, default=settings.ai_provider, choices=["mock", "openai", "gemini"], help="AI provider")
    parser.add_argument("--ui", action="store_true", help="Launch live web dashboard")
    parser.add_argument("--host", type=str, default=settings.dashboard_host, help="Dashboard host")
    parser.add_argument("--port", type=int, default=settings.dashboard_port, help="Dashboard port")

    args = parser.parse_args()

    if args.ui or (not args.goal):
        run_web_dashboard(args.host, args.port)
    else:
        run_cli_task(args.goal, args.provider)


if __name__ == "__main__":
    main()
