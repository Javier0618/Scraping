from app import db
from datetime import datetime

class ExtractionTask(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tmdb_id = db.Column(db.String(50)) # Nullable for auto-mode
    title = db.Column(db.String(255))
    media_type = db.Column(db.String(20), nullable=False) # 'movie' or 'series'
    status = db.Column(db.String(20), default='pending') # 'pending', 'in_progress', 'completed', 'failed'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_error = db.Column(db.Text)
    
    # Auto-mode fields
    is_auto = db.Column(db.Boolean, default=False)
    year = db.Column(db.Integer)
    page = db.Column(db.Integer, default=1)
    poster_url = db.Column(db.Text)
    
    # For series
    season = db.Column(db.Integer)
    episode = db.Column(db.Integer)
    
    # Results storage (JSON)
    results = db.Column(db.JSON)

class ScrapedLink(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('extraction_task.id'))
    server = db.Column(db.String(100))
    url = db.Column(db.Text, nullable=False)
    link_type = db.Column(db.String(50)) # 'embed', 'direct'
    language = db.Column(db.String(10))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
