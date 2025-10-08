"""
Text Prompt Client
A client for testing the text prompt server and simulating a book reading session.
"""

import asyncio
import json
import logging
import time
from typing import Optional, List, Dict
from datetime import datetime

import httpx
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
from rich.panel import Panel
from rich import print as rprint


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)
console = Console()


class TextPromptClient:
    """Client for interacting with the Text Prompt Server"""
    
    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url
        self.client = httpx.AsyncClient(timeout=30.0)
        self.session_id: Optional[str] = None
        self.current_position = 0
        self.total_prompts = 0
    
    async def __aenter__(self):
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.client.aclose()
    
    async def health_check(self) -> bool:
        """Check if server is healthy"""
        try:
            response = await self.client.get(f"{self.base_url}/health")
            response.raise_for_status()
            data = response.json()
            console.print(f"[green]✓ Server is healthy[/green]")
            console.print(f"  Active sessions: {data['active_sessions']}")
            return True
        except Exception as e:
            console.print(f"[red]✗ Health check failed: {e}[/red]")
            return False
    
    async def list_books(self) -> List[Dict]:
        """List available books"""
        try:
            response = await self.client.get(f"{self.base_url}/books")
            response.raise_for_status()
            return response.json()["books"]
        except Exception as e:
            logger.error(f"Failed to list books: {e}")
            return []
    
    async def create_session(self, user_id: Optional[str] = None, book_id: str = "default") -> str:
        """Create a new reading session"""
        try:
            data = {
                "user_id": user_id,
                "book_id": book_id
            }
            response = await self.client.post(f"{self.base_url}/sessions", json=data)
            response.raise_for_status()
            session_data = response.json()
            
            self.session_id = session_data["session_id"]
            self.total_prompts = session_data["total_prompts"]
            self.current_position = session_data["current_position"]
            
            console.print(f"[green]✓ Created session: {self.session_id}[/green]")
            return self.session_id
        except Exception as e:
            logger.error(f"Failed to create session: {e}")
            raise
    
    async def get_next_prompt(self) -> Optional[Dict]:
        """Get the next prompt from the server"""
        if not self.session_id:
            raise ValueError("No active session")
        
        try:
            response = await self.client.get(
                f"{self.base_url}/prompts/next",
                params={"session_id": self.session_id}
            )
            
            if response.status_code == 204:
                return None
            
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to get next prompt: {e}")
            return None
    
    async def get_batch_prompts(self, count: int = 5) -> List[Dict]:
        """Get a batch of prompts"""
        if not self.session_id:
            raise ValueError("No active session")
        
        try:
            response = await self.client.get(
                f"{self.base_url}/prompts/batch",
                params={"session_id": self.session_id, "count": count}
            )
            response.raise_for_status()
            data = response.json()
            return data["prompts"]
        except Exception as e:
            logger.error(f"Failed to get batch prompts: {e}")
            return []
    
    async def get_session_info(self) -> Optional[Dict]:
        """Get current session information"""
        if not self.session_id:
            return None
        
        try:
            response = await self.client.get(f"{self.base_url}/sessions/{self.session_id}")
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to get session info: {e}")
            return None
    
    async def get_session_stats(self) -> Optional[Dict]:
        """Get session statistics"""
        if not self.session_id:
            return None
        
        try:
            response = await self.client.get(f"{self.base_url}/stats/{self.session_id}")
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Failed to get session stats: {e}")
            return None
    
    async def delete_session(self) -> bool:
        """Delete the current session"""
        if not self.session_id:
            return False
        
        try:
            response = await self.client.delete(f"{self.base_url}/sessions/{self.session_id}")
            response.raise_for_status()
            console.print(f"[green]✓ Deleted session: {self.session_id}[/green]")
            self.session_id = None
            return True
        except Exception as e:
            logger.error(f"Failed to delete session: {e}")
            return False


class BookReader:
    """Simulates a continuous book reading session"""
    
    def __init__(self, client: TextPromptClient):
        self.client = client
        self.reading_speed = 2.0  # seconds per prompt
        self.prefetch_buffer: List[Dict] = []
        self.stats = {
            "prompts_read": 0,
            "start_time": None,
            "errors": 0
        }
    
    async def start_reading_session(self, book_id: str = "default", user_id: Optional[str] = None):
        """Start a continuous reading session"""
        console.print(Panel.fit(
            "[bold cyan]Starting Book Reading Session[/bold cyan]",
            border_style="cyan"
        ))
        
        # Create session
        await self.client.create_session(user_id=user_id, book_id=book_id)
        self.stats["start_time"] = time.time()
        
        # Initial prefetch
        await self._prefetch_prompts()
        
        # Start reading loop
        await self._reading_loop()
    
    async def _prefetch_prompts(self):
        """Prefetch prompts to buffer"""
        if len(self.prefetch_buffer) < 3:
            prompts = await self.client.get_batch_prompts(count=5)
            self.prefetch_buffer.extend(prompts)
            if prompts:
                console.print(f"[dim]Prefetched {len(prompts)} prompts[/dim]")
    
    async def _reading_loop(self):
        """Main reading loop"""
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console
        ) as progress:
            
            task = progress.add_task("[cyan]Reading...", total=None)
            
            while True:
                # Get next prompt (from buffer or server)
                prompt = await self._get_next_prompt()
                
                if prompt is None:
                    console.print("\n[yellow]📚 Finished reading![/yellow]")
                    break
                
                # Display prompt
                await self._display_prompt(prompt)
                
                # Simulate reading time
                await asyncio.sleep(self.reading_speed)
                
                # Update stats
                self.stats["prompts_read"] += 1
                
                # Prefetch more if needed
                if len(self.prefetch_buffer) < 2:
                    asyncio.create_task(self._prefetch_prompts())
                
                # Update progress
                progress.update(
                    task,
                    description=f"[cyan]Reading... ({self.stats['prompts_read']} prompts read)"
                )
        
        # Display final stats
        await self._display_final_stats()
    
    async def _get_next_prompt(self) -> Optional[Dict]:
        """Get next prompt from buffer or server"""
        if self.prefetch_buffer:
            return self.prefetch_buffer.pop(0)
        
        prompt = await self.client.get_next_prompt()
        return prompt
    
    async def _display_prompt(self, prompt: Dict):
        """Display a prompt to the console"""
        console.print("\n" + "="*60)
        console.print(f"[bold]Position {prompt['position'] + 1}:[/bold]")
        console.print(Panel(
            prompt['text'],
            title=f"[cyan]{prompt['prompt_id']}[/cyan]",
            border_style="blue"
        ))
        
        if prompt.get('metadata'):
            console.print(f"[dim]Metadata: {json.dumps(prompt['metadata'])}[/dim]")
        
        if prompt['is_last']:
            console.print("[yellow]⚠️  This is the last prompt[/yellow]")
    
    async def _display_final_stats(self):
        """Display reading session statistics"""
        stats = await self.client.get_session_stats()
        
        if stats:
            table = Table(title="Reading Session Statistics", show_header=False)
            table.add_column("Metric", style="cyan")
            table.add_column("Value", style="green")
            
            table.add_row("Session ID", stats['session_id'][:8] + "...")
            table.add_row("Prompts Read", str(stats['prompts_served']))
            table.add_row("Duration", f"{stats['duration_seconds']:.1f} seconds")
            table.add_row("Completion", f"{stats['completion_percentage']:.1f}%")
            table.add_row("Last Accessed", stats['last_accessed'])
            
            console.print("\n")
            console.print(table)


async def test_endpoints(client: TextPromptClient):
    """Test all server endpoints"""
    console.print(Panel.fit(
        "[bold yellow]Testing Server Endpoints[/bold yellow]",
        border_style="yellow"
    ))
    
    tests_passed = 0
    tests_failed = 0
    
    # Test 1: Health check
    console.print("\n[bold]Test 1: Health Check[/bold]")
    if await client.health_check():
        tests_passed += 1
    else:
        tests_failed += 1
    
    # Test 2: List books
    console.print("\n[bold]Test 2: List Books[/bold]")
    books = await client.list_books()
    if books:
        console.print(f"[green]✓ Found {len(books)} book(s)[/green]")
        for book in books:
            console.print(f"  - {book['book_id']}: {book['description']}")
        tests_passed += 1
    else:
        console.print("[red]✗ Failed to list books[/red]")
        tests_failed += 1
    
    # Test 3: Create session
    console.print("\n[bold]Test 3: Create Session[/bold]")
    try:
        session_id = await client.create_session(user_id="test_user")
        tests_passed += 1
    except Exception as e:
        console.print(f"[red]✗ Failed: {e}[/red]")
        tests_failed += 1
        return
    
    # Test 4: Get session info
    console.print("\n[bold]Test 4: Get Session Info[/bold]")
    session_info = await client.get_session_info()
    if session_info:
        console.print(f"[green]✓ Session info retrieved[/green]")
        console.print(f"  Total prompts: {session_info['total_prompts']}")
        tests_passed += 1
    else:
        console.print("[red]✗ Failed to get session info[/red]")
        tests_failed += 1
    
    # Test 5: Get next prompt
    console.print("\n[bold]Test 5: Get Next Prompt[/bold]")
    prompt = await client.get_next_prompt()
    if prompt:
        console.print(f"[green]✓ Got prompt: {prompt['prompt_id']}[/green]")
        console.print(f"  Text preview: {prompt['text'][:100]}...")
        tests_passed += 1
    else:
        console.print("[red]✗ Failed to get next prompt[/red]")
        tests_failed += 1
    
    # Test 6: Get batch prompts
    console.print("\n[bold]Test 6: Get Batch Prompts[/bold]")
    batch = await client.get_batch_prompts(count=3)
    if batch:
        console.print(f"[green]✓ Got batch of {len(batch)} prompts[/green]")
        tests_passed += 1
    else:
        console.print("[red]✗ Failed to get batch prompts[/red]")
        tests_failed += 1
    
    # Test 7: Get session stats
    console.print("\n[bold]Test 7: Get Session Stats[/bold]")
    stats = await client.get_session_stats()
    if stats:
        console.print(f"[green]✓ Got session stats[/green]")
        console.print(f"  Completion: {stats['completion_percentage']:.1f}%")
        tests_passed += 1
    else:
        console.print("[red]✗ Failed to get session stats[/red]")
        tests_failed += 1
    
    # Test 8: Delete session
    console.print("\n[bold]Test 8: Delete Session[/bold]")
    if await client.delete_session():
        tests_passed += 1
    else:
        console.print("[red]✗ Failed to delete session[/red]")
        tests_failed += 1
    
    # Summary
    console.print("\n" + "="*60)
    console.print(Panel.fit(
        f"[bold]Test Summary[/bold]\n"
        f"[green]Passed: {tests_passed}[/green] | "
        f"[red]Failed: {tests_failed}[/red]",
        border_style="cyan"
    ))


async def main():
    """Main function to run tests and simulation"""
    console.print(Panel.fit(
        "[bold magenta]Text Prompt Client[/bold magenta]\n"
        "Testing server endpoints and simulating reading session",
        border_style="magenta"
    ))
    
    async with TextPromptClient() as client:
        # Run endpoint tests
        await test_endpoints(client)
        
        # Wait a bit before starting reading session
        console.print("\n[dim]Waiting 2 seconds before starting reading session...[/dim]")
        await asyncio.sleep(2)
        
        # Simulate reading session
        reader = BookReader(client)
        await reader.start_reading_session(user_id="demo_user")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted by user[/yellow]")
    except Exception as e:
        console.print(f"\n[red]Error: {e}[/red]")
        logger.exception("Unhandled exception")