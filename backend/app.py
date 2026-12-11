# app.py
import os
from flask import Flask, jsonify
from flask_cors import CORS
from routes.medicoes import medicoes_bp
import config

app = Flask(__name__)

# Reject oversized bodies before the endpoint parses JSON. A firmware reading is
# a few hundred bytes; 64 KB leaves room for a 16-reading laboratory batch.
app.config['MAX_CONTENT_LENGTH'] = 64 * 1024


@app.errorhandler(413)
def payload_too_large(error):
    return jsonify({'success': False, 'error': 'Payload muito grande'}), 413

# Fail fast if the database was never bootstrapped.
# Note: `import app` requires an initialized DB (config.connect() runs here).
_startup_conn = config.connect()
_startup_conn.close()
CORS(app)

# Registrar as rotas
app.register_blueprint(medicoes_bp)

if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
