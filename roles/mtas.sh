# MTAS of the operator (/opt/lab/py/nf/mtas.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start mtas lab_supervise python3 -u /opt/lab/py/nf/mtas.py
