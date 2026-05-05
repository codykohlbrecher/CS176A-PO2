#!/usr/bin/env python3

# What Needs to Be Built:
#   1. HTTP request parser   — split on \r\n\r\n, parse method/path/headers
#   2. select.select() loop  — track the listening socket + all open client
#                              sockets; buffer partial reads per connection;
#                              keep connections open after responding (keep-alive)
#   3. HTTP response builder — status line, Content-Type, Content-Length, body
#   4. Full error handling   — 400, 404, 501
#
# FileReader (file_reader.py):
#   5. get()  — returns file bytes, or an HTML directory listing, or None
#   6. head() — returns byte count, or None

#!/usr/bin/env python3

import socket
import sys
import select

from file_reader import FileReader


STATUS_TEXT = {
    200: "OK",
    400: "Bad Request",
    404: "Not Found",
    501: "Method Unimplemented",
}


MIME_TYPES = {
    ".html": "text/html",
    ".htm": "text/html",
    ".css": "text/css",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
}


def get_mime_type(path, body=None):
    lower_path = path.lower()

    for ending in MIME_TYPES:
        if lower_path.endswith(ending):
            return MIME_TYPES[ending]

    if body is not None and body.startswith(b"<html>"):
        return "text/html"

    return "application/octet-stream"


def make_error_body(code):
    reason = STATUS_TEXT[code]
    return f"<html><body><h1>{code} {reason}</h1></body></html>".encode("utf-8")


def build_response(code, content_type, body, keep_alive=True, head_only=False, content_length=None):
    reason = STATUS_TEXT[code]

    if content_length is None:
        content_length = len(body)

    connection_value = "keep-alive" if keep_alive else "close"

    headers = (
        f"HTTP/1.1 {code} {reason}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {content_length}\r\n"
        f"Connection: {connection_value}\r\n"
        "\r\n"
    ).encode("utf-8")

    if head_only:
        return headers

    return headers + body


def parse_request(raw_header):
    try:
        header_text = raw_header.decode("iso-8859-1")
    except UnicodeDecodeError:
        raise ValueError("bad header encoding")

    lines = header_text.split("\r\n")

    if len(lines) == 0 or lines[0].strip() == "":
        raise ValueError("empty request")

    request_parts = lines[0].split()

    if len(request_parts) != 3:
        raise ValueError("bad request line")

    method = request_parts[0]
    path = request_parts[1]
    version = request_parts[2]

    if not path.startswith("/"):
        raise ValueError("bad path")

    if not version.startswith("HTTP/"):
        raise ValueError("bad http version")

    headers = {}
    cookies = []

    for line in lines[1:]:
        if line == "":
            continue

        if ":" not in line:
            raise ValueError("bad header line")

        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()

        headers[key] = value

        if key == "cookie":
            raw_cookie_line = value.encode("iso-8859-1")

            for cookie in raw_cookie_line.split(b";"):
                cookie = cookie.strip()

                if cookie:
                    cookies.append(cookie)

    return method, path, version, headers, cookies


def log_request(address, method, path):
    ip, port = address
    print(f"[REQU] [{ip}:{port}] {method} request for {path}")


def log_error(address, method, code):
    ip, port = address
    print(f"[ERRO] [{ip}:{port}] {method} request returned error {code}")


def handle_request(raw_header, file_reader, address):
    try:
        method, path, version, headers, cookies = parse_request(raw_header)
    except ValueError:
        body = make_error_body(400)
        log_error(address, "BAD", 400)
        return build_response(400, "text/html", body, keep_alive=False), False

    clean_path = path.split("?", 1)[0]

    log_request(address, method, clean_path)

    connection_header = headers.get("connection", "").lower()

    if version == "HTTP/1.0":
        keep_alive = connection_header == "keep-alive"
    else:
        keep_alive = connection_header != "close"

    if method not in ["GET", "HEAD"]:
        body = make_error_body(501)
        log_error(address, method, 501)
        return build_response(501, "text/html", body, keep_alive=keep_alive), keep_alive

    if method == "GET":
        body = file_reader.get(clean_path, cookies)

        if body is None:
            body = make_error_body(404)
            log_error(address, method, 404)
            return build_response(404, "text/html", body, keep_alive=keep_alive), keep_alive

        content_type = get_mime_type(clean_path, body)
        return build_response(200, content_type, body, keep_alive=keep_alive), keep_alive

    if method == "HEAD":
        size = file_reader.head(clean_path, cookies)

        if size is None:
            body = make_error_body(404)
            log_error(address, method, 404)
            return build_response(404, "text/html", body, keep_alive=keep_alive, head_only=True), keep_alive

        content_type = get_mime_type(clean_path)
        return build_response(
            200,
            content_type,
            b"",
            keep_alive=keep_alive,
            head_only=True,
            content_length=size
        ), keep_alive


def close_client(client, sockets, buffers, addresses):
    if client in sockets:
        sockets.remove(client)

    if client in buffers:
        del buffers[client]

    if client in addresses:
        del addresses[client]

    client.close()


def main():
    if len(sys.argv) != 3:
        print("Usage: ./jewel.py <HTTP port> <filesystem root>")
        sys.exit(1)

    port = int(sys.argv[1])
    file_path = sys.argv[2]

    file_reader = FileReader(file_path)

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.bind(("0.0.0.0", port))
    server_socket.listen(50)

    sockets = [server_socket]
    buffers = {}
    addresses = {}

    while True:
        readable, _, broken = select.select(sockets, [], sockets)

        for bad_socket in broken:
            if bad_socket is not server_socket:
                close_client(bad_socket, sockets, buffers, addresses)

        for current_socket in readable:
            if current_socket is server_socket:
                client, address = server_socket.accept()

                sockets.append(client)
                buffers[client] = b""
                addresses[client] = address

                ip, port_number = address
                print(f"[CONN] Connection from {ip} on port {port_number}")

            else:
                try:
                    data = current_socket.recv(4096)
                except OSError:
                    close_client(current_socket, sockets, buffers, addresses)
                    continue

                if data == b"":
                    close_client(current_socket, sockets, buffers, addresses)
                    continue

                buffers[current_socket] += data

                while b"\r\n\r\n" in buffers[current_socket]:
                    raw_header, leftover = buffers[current_socket].split(b"\r\n\r\n", 1)
                    buffers[current_socket] = leftover

                    address = addresses[current_socket]

                    response, keep_alive = handle_request(
                        raw_header,
                        file_reader,
                        address
                    )

                    try:
                        current_socket.sendall(response)
                    except OSError:
                        close_client(current_socket, sockets, buffers, addresses)
                        break

                    if not keep_alive:
                        close_client(current_socket, sockets, buffers, addresses)
                        break


if __name__ == "__main__":
    main()
