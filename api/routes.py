import logging
from flask import Blueprint, jsonify, current_app, request

logger = logging.getLogger(__name__)

api_bp = Blueprint('api', __name__)

def get_db():
    return current_app.config['DB_MANAGER']

@api_bp.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint to verify API and DB connection."""
    db = get_db()
    status = "healthy"
    try:
        # Check DB connection
        with db.get_connection():
            pass
    except Exception as e:
        logger.error(f"DB Health check failed: {e}")
        status = "unhealthy"
        
    return jsonify({
        "status": status,
        "service": "ETL Downstream API"
    })

@api_bp.route('/data/ohlcv', methods=['GET'])
def get_ohlcv():
    """Get Daily OHLCV data."""
    db = get_db()
    limit = request.args.get('limit', default=100, type=int)
    limit = min(limit, 1000)
    
    query = """
        SELECT trade_date, open_price, high_price, low_price, close_price, volume 
        FROM fact_daily_ohlcv 
        ORDER BY trade_date DESC 
        LIMIT %s
    """
    
    try:
        with db.get_cursor(dictionary=True) as cursor:
            cursor.execute(query, (limit,))
            rows = cursor.fetchall()
            
            # Format dates to ISO strings
            for row in rows:
                if row.get('trade_date'):
                    row['trade_date'] = row['trade_date'].isoformat()
                    
            return jsonify({"count": len(rows), "data": rows})
    except Exception as e:
        logger.error(f"Error fetching OHLCV data: {e}")
        return jsonify({"error": str(e)}), 500

@api_bp.route('/data/moving-averages', methods=['GET'])
def get_moving_averages():
    """Get Moving Averages data."""
    db = get_db()
    limit = request.args.get('limit', default=100, type=int)
    limit = min(limit, 1000)
    
    query = """
        SELECT trade_date, close_price, sma_7, sma_20, sma_50, sma_200, ema_12, ema_26, golden_cross, death_cross
        FROM fact_moving_averages 
        ORDER BY trade_date DESC 
        LIMIT %s
    """
    
    try:
        with db.get_cursor(dictionary=True) as cursor:
            cursor.execute(query, (limit,))
            rows = cursor.fetchall()
            
            for row in rows:
                if row.get('trade_date'):
                    row['trade_date'] = row['trade_date'].isoformat()
                    
            return jsonify({"count": len(rows), "data": rows})
    except Exception as e:
        logger.error(f"Error fetching moving averages: {e}")
        return jsonify({"error": str(e)}), 500

@api_bp.route('/data/returns', methods=['GET'])
def get_returns():
    """Get Daily Returns and Volatility data."""
    db = get_db()
    limit = request.args.get('limit', default=100, type=int)
    limit = min(limit, 1000)
    
    query = """
        SELECT trade_date, close_price, prev_close, daily_return_pct, cumulative_return, rolling_vol_20d, vwap
        FROM fact_daily_returns 
        ORDER BY trade_date DESC 
        LIMIT %s
    """
    
    try:
        with db.get_cursor(dictionary=True) as cursor:
            cursor.execute(query, (limit,))
            rows = cursor.fetchall()
            
            for row in rows:
                if row.get('trade_date'):
                    row['trade_date'] = row['trade_date'].isoformat()
                    
            return jsonify({"count": len(rows), "data": rows})
    except Exception as e:
        logger.error(f"Error fetching returns: {e}")
        return jsonify({"error": str(e)}), 500

@api_bp.route('/data/signals', methods=['GET'])
def get_signals():
    """Get Trading Signals data."""
    db = get_db()
    limit = request.args.get('limit', default=100, type=int)
    limit = min(limit, 1000)
    
    query = """
        SELECT trade_date, close_price, signal_type, signal_strength, sma_cross_signal, volume_spike, high_52w, low_52w, is_52w_high, is_52w_low
        FROM fact_trading_signals 
        ORDER BY trade_date DESC 
        LIMIT %s
    """
    
    try:
        with db.get_cursor(dictionary=True) as cursor:
            cursor.execute(query, (limit,))
            rows = cursor.fetchall()
            
            for row in rows:
                if row.get('trade_date'):
                    row['trade_date'] = row['trade_date'].isoformat()
                    
            return jsonify({"count": len(rows), "data": rows})
    except Exception as e:
        logger.error(f"Error fetching signals: {e}")
        return jsonify({"error": str(e)}), 500
