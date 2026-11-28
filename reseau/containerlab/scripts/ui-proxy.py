"""TCP forwarder from localhost-published Docker ports to the Admin VLAN UIs."""
import socket
import threading

ROUTES = {
    18080: ("10.10.30.40", 8080),  # patient/soignant dashboard
    13000: ("10.10.30.40", 3000),  # Grafana
    19090: ("10.10.30.40", 9090),  # Prometheus
}


def pump(source, destination):
    try:
        while True:
            data = source.recv(65536)
            if not data:
                break
            destination.sendall(data)
    except OSError:
        pass
    finally:
        try:
            destination.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def handle(client, target):
    try:
        upstream = socket.create_connection(target, timeout=5)
        client.settimeout(None)
        threading.Thread(target=pump, args=(client, upstream), daemon=True).start()
        pump(upstream, client)
        upstream.close()
    except OSError:
        pass
    finally:
        client.close()


def serve(local_port, target):
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("0.0.0.0", local_port))
    listener.listen(64)
    while True:
        client, _ = listener.accept()
        threading.Thread(target=handle, args=(client, target), daemon=True).start()


for port, backend in ROUTES.items():
    threading.Thread(target=serve, args=(port, backend), daemon=True).start()

threading.Event().wait()
