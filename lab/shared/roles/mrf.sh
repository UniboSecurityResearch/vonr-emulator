# MRF of the operator (/shared/py/nf/mrf.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start mrf lab_supervise python3 -u /shared/py/nf/mrf.py
