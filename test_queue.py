#!/usr/bin/env python3
"""
Quick test script to verify job queue processes one at a time.
Submits 3 jobs simultaneously and watches them process sequentially.
"""
import asyncio
import httpx
import os
from datetime import datetime

BASE_URL = "http://localhost:5000"
USERNAME = os.getenv("BASIC_AUTH_USERNAME", "admin")
PASSWORD = os.getenv("BASIC_AUTH_PASSWORD", "password123")

# Test URLs (using short videos for quick testing)
TEST_URLS = [
    "https://www.youtube.com/watch?v=jNQXAC9IVRw",  # First video
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",  # Second video
    "https://www.youtube.com/watch?v=9bZkp7q19f0",  # Third video
]

async def submit_job(client, url):
    """Submit a download job via API"""
    response = await client.post(
        f"{BASE_URL}/api/download",
        json={"url": url},
        auth=(USERNAME, PASSWORD)
    )
    data = response.json()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Job submitted: {data['job_id']} (Queue position: {data.get('queue_position', 'N/A')})")
    return data['job_id']

async def check_status(client, job_id):
    """Check job status"""
    response = await client.get(
        f"{BASE_URL}/api/status/{job_id}",
        auth=(USERNAME, PASSWORD)
    )
    return response.json()

async def main():
    print("=" * 60)
    print("Testing Job Queue - Submitting 3 jobs simultaneously")
    print("=" * 60)
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        # Submit all 3 jobs at once
        print("\n1. Submitting all jobs simultaneously...")
        job_ids = await asyncio.gather(*[submit_job(client, url) for url in TEST_URLS])
        
        print(f"\nSubmitted {len(job_ids)} jobs. They should process one at a time.")
        print("\n2. Monitoring job statuses...\n")
        
        # Monitor until all complete
        completed = set()
        while len(completed) < len(job_ids):
            for job_id in job_ids:
                if job_id not in completed:
                    status = await check_status(client, job_id)
                    if status['status'] in ['completed', 'error']:
                        completed.add(job_id)
                        print(f"[{datetime.now().strftime('%H:%M:%S')}] Job {job_id[:8]}... {status['status'].upper()}")
            
            await asyncio.sleep(2)
        
        print("\n" + "=" * 60)
        print(f"All {len(job_ids)} jobs completed!")
        print("=" * 60)
        
        # Show final status
        print("\nFinal Status:")
        for i, job_id in enumerate(job_ids, 1):
            status = await check_status(client, job_id)
            print(f"  Job {i}: {status['status']} - {status.get('title', 'N/A')}")

if __name__ == "__main__":
    asyncio.run(main())
