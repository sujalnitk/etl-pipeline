import logging
from flask import Flask, jsonify
from flask_cors import CORS

from config.settings import load_settings
from db.connection import DatabaseManager
from api.routes import api_bp

logger = logging.getLogger(__name__)

def create_app():
    """Create and configure the Flask application."""
    app = Flask(__name__)
    CORS(app)  # Enable Cross-Origin Resource Sharing
    
    # Load settings and setup DB
    settings = load_settings()
    db_manager = DatabaseManager(settings)
    # Ensure database exists
    try:
        db_manager.ensure_database_exists()
    except Exception as e:
        logger.error(f"Could not connect to database on startup: {e}")
    
    # Make db_manager available to routes via app config
    app.config['DB_MANAGER'] = db_manager
    
    # Register blueprints
    app.register_blueprint(api_bp, url_prefix='/api/v1')
    
    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"error": "Not Found"}), 404
        
    @app.errorhandler(500)
    def server_error(e):
        return jsonify({"error": "Internal Server Error"}), 500
        
    return app

if __name__ == "__main__":
    import os
    # Default to 5000 if not specified
    port = int(os.environ.get("PORT", 5000))
    app = create_app()
    app.run(host="0.0.0.0", port=port, debug=True)
