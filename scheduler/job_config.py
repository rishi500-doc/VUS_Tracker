"""
Enhanced Scheduler Configuration
================================

Manages all background jobs: evidence fetching, evidence indexing,
model retraining, database maintenance, and health checks.

Uses APScheduler with cron jobs and intervals.
"""

import logging
import threading
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)

# Global scheduler instance
_scheduler = None
_scheduler_lock = threading.Lock()


class JobManager:
    """
    Manages scheduled jobs with status tracking and error handling.
    """
    
    def __init__(self):
        self.job_status = {}
        self.job_history = {}
    
    def record_job_start(self, job_name: str):
        """Record job start time."""
        self.job_status[job_name] = {
            "status": "running",
            "start_time": datetime.now().isoformat(),
            "end_time": None,
            "duration_seconds": 0,
            "error": None
        }
    
    def record_job_end(self, job_name: str, error: str = None):
        """Record job end time and result."""
        if job_name not in self.job_status:
            return
        
        start = datetime.fromisoformat(self.job_status[job_name]["start_time"])
        duration = (datetime.now() - start).total_seconds()
        
        self.job_status[job_name].update({
            "status": "error" if error else "success",
            "end_time": datetime.now().isoformat(),
            "duration_seconds": round(duration, 2),
            "error": error
        })
        
        # Keep history
        if job_name not in self.job_history:
            self.job_history[job_name] = []
        self.job_history[job_name].append(self.job_status[job_name].copy())
        
        # Limit history to last 50 runs
        if len(self.job_history[job_name]) > 50:
            self.job_history[job_name] = self.job_history[job_name][-50:]
    
    def get_job_status(self, job_name: str = None) -> dict:
        """Get status of one or all jobs."""
        if job_name:
            return self.job_status.get(job_name, {"status": "unknown"})
        return self.job_status
    
    def get_job_history(self, job_name: str) -> list:
        """Get execution history for a job."""
        return self.job_history.get(job_name, [])


# Global job manager
job_manager = JobManager()


# ==================================================
# SCHEDULED JOBS
# ==================================================

def job_evidence_fetcher():
    """
    Fetch evidence from all external sources for all variants.
    Scheduled: Weekly (Sunday 2:00 AM)
    """
    job_name = "evidence_fetcher"
    job_manager.record_job_start(job_name)
    
    try:
        from scheduler.scheduler import run_evidence_fetchers
        run_evidence_fetchers()
        job_manager.record_job_end(job_name)
        logger.info(f"✅ Evidence fetcher completed")
    except Exception as e:
        job_manager.record_job_end(job_name, str(e))
        logger.error(f"❌ Evidence fetcher failed: {e}")


def job_evidence_indexing():
    """
    Index recent evidence entries to RAG system.
    Scheduled: Daily (3:00 AM)
    """
    job_name = "evidence_indexing"
    job_manager.record_job_start(job_name)
    
    try:
        from ai.evidence_manager import evidence_manager
        from database.models import EvidenceHistory
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy import create_engine
        from datetime import datetime, timedelta
        
        DATABASE_URL = "postgresql://postgres:rishi@localhost:5432/vus_tracker"
        engine = create_engine(DATABASE_URL)
        SessionLocal = sessionmaker(bind=engine)
        
        db = SessionLocal()
        
        # Get evidence from last 24 hours
        since = datetime.now() - timedelta(hours=24)
        recent = db.query(EvidenceHistory).filter(
            EvidenceHistory.date_checked >= since
        ).all()
        
        evidence_list = []
        for eh in recent:
            evidence_list.append({
                "text": f"{eh.source}: {eh.evidence_type} changed from {eh.old_value} to {eh.new_value}",
                "source": eh.source,
                "gene": "unknown",  # Would need variant lookup
                "evidence_type": eh.evidence_type,
                "date": eh.date_checked.isoformat()
            })
        
        if evidence_list:
            result = evidence_manager.add_evidence(evidence_list, "daily_indexing")
            logger.info(f"Indexed {result['added']} evidence items")
        
        db.close()
        job_manager.record_job_end(job_name)
        logger.info(f"✅ Evidence indexing completed")
        
    except Exception as e:
        job_manager.record_job_end(job_name, str(e))
        logger.error(f"❌ Evidence indexing failed: {e}")


def job_database_maintenance():
    """
    Clean up old records and optimize database.
    Scheduled: Weekly (Saturday 5:00 AM)
    """
    job_name = "database_maintenance"
    job_manager.record_job_start(job_name)
    
    try:
        from database.models import EvidenceHistory, Alert
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy import create_engine, delete
        from datetime import datetime, timedelta
        
        DATABASE_URL = "postgresql://postgres:rishi@localhost:5432/vus_tracker"
        engine = create_engine(DATABASE_URL)
        SessionLocal = sessionmaker(bind=engine)
        
        db = SessionLocal()
        
        # Delete evidence history older than 90 days
        cutoff = datetime.now() - timedelta(days=90)
        old_count = db.query(EvidenceHistory).filter(
            EvidenceHistory.date_checked < cutoff
        ).delete()
        
        # Delete resolved alerts older than 30 days
        old_alerts = db.query(Alert).filter(
            Alert.status == "resolved",
            Alert.created_at < datetime.now() - timedelta(days=30)
        ).delete()
        
        db.commit()
        db.close()
        
        logger.info(f"Deleted {old_count} old evidence records and {old_alerts} resolved alerts")
        job_manager.record_job_end(job_name)
        logger.info(f"✅ Database maintenance completed")
        
    except Exception as e:
        job_manager.record_job_end(job_name, str(e))
        logger.error(f"❌ Database maintenance failed: {e}")


def job_health_check():
    """
    Check system health and log status.
    Scheduled: Every 1 hour
    """
    job_name = "health_check"
    job_manager.record_job_start(job_name)
    
    try:
        from ai.cost_control import llm_tracker
        from database.models import Variant
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy import create_engine
        
        DATABASE_URL = "postgresql://postgres:rishi@localhost:5432/vus_tracker"
        engine = create_engine(DATABASE_URL)
        SessionLocal = sessionmaker(bind=engine)
        
        db = SessionLocal()
        variant_count = db.query(Variant).count()
        db.close()
        
        llm_stats = llm_tracker.get_global_stats()
        
        logger.info(f"Health Check: {variant_count} variants in DB, OpenAI budget at {llm_stats['budget_used_percent']}%")
        job_manager.record_job_end(job_name)
        
    except Exception as e:
        job_manager.record_job_end(job_name, str(e))
        logger.error(f"❌ Health check failed: {e}")


# ==================================================
# SCHEDULER MANAGEMENT
# ==================================================

def get_scheduler() -> BackgroundScheduler:
    """Get or create the global scheduler instance."""
    global _scheduler
    
    if _scheduler is None:
        with _scheduler_lock:
            if _scheduler is None:
                _scheduler = BackgroundScheduler()
    
    return _scheduler


def start_scheduler(run_immediately: bool = False):
    """
    Start the background scheduler with all configured jobs.
    
    Args:
        run_immediately: If True, run all jobs immediately on startup
    """
    scheduler = get_scheduler()
    
    if scheduler.running:
        logger.warning("Scheduler is already running")
        return
    
    # Add all scheduled jobs
    scheduler.add_job(
        job_evidence_fetcher,
        CronTrigger(day_of_week="sun", hour=2, minute=0),
        id="evidence_fetcher",
        name="Evidence Fetcher (Weekly)",
        replace_existing=True
    )
    
    scheduler.add_job(
        job_evidence_indexing,
        CronTrigger(hour=3, minute=0),
        id="evidence_indexing",
        name="Evidence Indexing (Daily)",
        replace_existing=True
    )
    

    scheduler.add_job(
        job_database_maintenance,
        CronTrigger(day_of_week="sat", hour=5, minute=0),
        id="database_maintenance",
        name="Database Maintenance (Weekly)",
        replace_existing=True
    )
    
    scheduler.add_job(
        job_health_check,
        IntervalTrigger(hours=1),
        id="health_check",
        name="Health Check (Hourly)",
        replace_existing=True
    )
    
    scheduler.start()
    logger.info("✅ Scheduler started with 4 jobs")
    
    if run_immediately:
        logger.info("Running all jobs immediately on startup...")
        job_evidence_fetcher()
        job_evidence_indexing()
        job_database_maintenance()


def stop_scheduler():
    """Stop the background scheduler."""
    scheduler = get_scheduler()
    
    if scheduler.running:
        scheduler.shutdown()
        logger.info("Scheduler stopped")


def restart_scheduler():
    """Restart the background scheduler."""
    stop_scheduler()
    start_scheduler()


def get_scheduler_status() -> dict:
    """Get current scheduler status and job information."""
    scheduler = get_scheduler()
    
    jobs_info = []
    for job in scheduler.get_jobs():
        jobs_info.append({
            "id": job.id,
            "name": job.name,
            "trigger": str(job.trigger),
            "next_run": str(job.next_run_time) if job.next_run_time else "Not scheduled"
        })
    
    return {
        "running": scheduler.running,
        "jobs": jobs_info,
        "job_status": job_manager.get_job_status()
    }
