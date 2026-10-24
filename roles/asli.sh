# ASLI of the operator (/opt/lab/py/nf/asli.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start asli lab_supervise python3 -u /opt/lab/py/nf/asli.py
