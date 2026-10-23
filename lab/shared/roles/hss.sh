# HSS of the IMS domain (PyHSS): Diameter Cx towards I-CSCF and S-CSCF, REST API on :8080 (provisioning)
lab_nf pyhss
lab_gw "$ROUTER_IMS_IP"
lab_dns
mkdir -p /pyhss/log
cd /pyhss || exit 1
lab_start pyhss bash /mnt/pyhss/pyhss_init.sh
lab_start provision bash /mnt/pyhss/provision.sh
