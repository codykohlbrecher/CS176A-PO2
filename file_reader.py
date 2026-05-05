# What Needs to Be Built:
#   get()  — given a filepath (relative to the server root):
#              • if it's a file, return its contents as bytes
#              • if it's a directory, return a simple HTML page as bytes:
#                    <html><body><h1>/the/path</h1></body></html>
#              • if it does not exist, return None
#   head() — same logic as get(), but return the byte count (int) instead
#            of the contents, or None if the path does not exist
class FileReader:
    def __init__(self, root):
        self.root = root

    def get(self, filepath, cookies):
        full_path = self.root + "/" + filepath.lstrip("/")

        try:
            with open(full_path, "rb") as f:
                return f.read()
        except IsADirectoryError:
            html = f"<html><body><h1>{filepath}</h1></body></html>"
            return html.encode("utf-8")
        except FileNotFoundError:
            return None

    def head(self, filepath, cookies):
        data = self.get(filepath, cookies)

        if data is None:
            return None

        return len(data)
