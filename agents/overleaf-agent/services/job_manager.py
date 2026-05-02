# This file implements the JobManager, which tracks the lifecycle and progress
# of review submissions. It uses an in-memory dictionary to store job states
# and an asyncio.Task dictionary to keep track of running background processes.

import asyncio
from typing import Any, Dict, Optional


class JobManager:
    def __init__(self):
        # In-memory database for job metadata: { job_id: job_data_dict }
        self.db: Dict[str, Dict[str, Any]] = {}
        # Storage for the actual asyncio tasks: { job_id: asyncio.Task }
        self.tasks: Dict[str, asyncio.Task] = {}
        # Only one job runs at a time; others wait in the asyncio queue
        self.semaphore = asyncio.Semaphore(1)

    # Initializes a new job entry in the database with 'queued' status and empty progress trackers.
    # 'job_id' (str): Unique identifier for the job.
    # 'url' (str): The Overleaf project URL being processed.
    def create_job(self, job_id: str, url: str) -> None:
        self.db[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "result": None,
            "findings": [],
            "error": None,
            "url": url,
            "progress": {
                "total_files": 0,
                "files_processed": 0,
                "total_findings": 0,
                "comments_posted": 0,
                "comments_failed": 0,
            },
        }

    # Updates general job attributes (e.g., status, result, or error).
    # 'job_id' (str): The target job.
    # 'updates' (dict): Key-value pairs to merge into the job's record.
    def update_job(self, job_id: str, updates: Dict[str, Any]) -> None:
        if job_id in self.db:
            self.db[job_id].update(updates)

    # Updates the 'progress' nested dictionary within a job record.
    # 'job_id' (str): The target job.
    # 'progress_updates' (dict): Progress metrics to update (e.g., files_processed).
    def update_progress(self, job_id: str, progress_updates: Dict[str, Any]) -> None:
        if job_id in self.db:
            self.db[job_id]["progress"].update(progress_updates)

    # Retrieves the complete data record for a given job.
    # 'job_id' (str): The ID of the job to retrieve.
    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        return self.db.get(job_id)

    # Links an asyncio.Task to a job ID so it can be tracked or cancelled if needed.
    # 'job_id' (str): The ID of the job.
    # 'task' (asyncio.Task): The background task object.
    def set_task(self, job_id: str, task: asyncio.Task) -> None:
        self.tasks[job_id] = task

    # Removes the task from the tracking dictionary once it has completed or failed.
    # 'job_id' (str): The ID of the job to cleanup.
    def remove_task(self, job_id: str) -> None:
        self.tasks.pop(job_id, None)


# Singleton instance of JobManager used by the API routes.
job_manager = JobManager()
