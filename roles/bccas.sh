# BCCAS of the operator: the AS of the iFCs of the BCC group (/opt/lab/py/nf/bccas.py, port 5060) and the conference
# focus of the conference factory PSI (/opt/lab/py/nf/bccas_focus.py, port 5070)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start bccas lab_supervise python3 -u /opt/lab/py/nf/bccas.py
lab_start bccas-focus lab_supervise python3 -u /opt/lab/py/nf/bccas_focus.py
