# MTAS of the operator (/shared/py/nf/mtas.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start mtas lab_supervise python3 -u /shared/py/nf/mtas.py
