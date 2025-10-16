from app import app
import os

if __name__ == '__main__':
    # Create the upload folder if it does not exist
    if not os.path.exists(app.config['UPLOAD_FOLDER']):
        os.makedirs(app.config['UPLOAD_FOLDER'])
    
    # Run the Flask application
    app.run(debug=True)
