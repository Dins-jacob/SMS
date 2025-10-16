import subprocess

# Specify the path to the wkhtmltopdf executable
path_to_wkhtmltopdf = '/usr/local/bin/wkhtmltopdf'  # Update this path according to your system

def generate_pdf(html_content):
    try:
        result = subprocess.run(
            [path_to_wkhtmltopdf, '--enable-local-file-access', '-', '-'],
            input=html_content.encode('utf-8'),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"wkhtmltopdf failed: {e.stderr.decode('utf-8')}")

html_content = "<html><body><h1>Hello, World!</h1></body></html>"  # Define html_content
pdf = generate_pdf(html_content)
