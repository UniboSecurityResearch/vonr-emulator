# ECSCF of the operator (/shared/py/nf/ecscf.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start ecscf lab_supervise python3 -u /shared/py/nf/ecscf.py
