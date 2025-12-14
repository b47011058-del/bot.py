import nmap
import socket

def get_network_range():
    """تحديد نطاق الشبكة الحالية تلقائياً."""
    hostname = socket.gethostname()
    ip_address = socket.gethostbyname(hostname)
    network_parts = ip_address.split('.')
    network_range = f"{network_parts[0]}.{network_parts[1]}.{network_parts[2]}.0/24"
    return network_range

def scan_network(network_range):
    """فحص جميع الأجهزة المتصلة بالشبكة."""
    nm = nmap.PortScanner()
    print(f"بدء فحص الشبكة: {network_range}... هذا قد يستغرق بعض الوقت. 😈")
    
    # -sn: Ping Scan (لا تفحص المنافذ، فقط تكتشف الأجهزة)
    # -T4: تسريع عملية الفحص
    nm.scan(hosts=network_range, arguments='-sn -T4')
    
    hosts_list = [(x, nm[x]['status']['state']) for x in nm.all_hosts()]
    
    if not hosts_list:
        print("لم يتم العثور على أي أجهزة متصلة. 😢")
    else:
        print("\n--- الأجهزة المكتشفة ---")
        for host, status in hosts_list:
            try:
                hostname = socket.gethostbyaddr(host)[0]
            except socket.herror:
                hostname = "N/A"
            print(f"الجهاز: {hostname} | IP: {host} | الحالة: {status}")
        print("------------------------")

if __name__ == "__main__":
    network = get_network_range()
    scan_network(network)
