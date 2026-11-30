import java.net.*;

/** Explicit opt-in; numeric literal only (no DNS, wildcard or public listener). */
final class PilotEndpoint {
    static final int PORT=18443;
    static InetAddress literal(String value)throws UnknownHostException {
        String[] fields=value.split("\\.",-1); byte[] bytes=new byte[4];
        if(fields.length!=4)throw new IllegalArgumentException("expected pilot IPv4");
        for(int i=0;i<4;i++){
            if(!fields[i].matches("0|[1-9][0-9]{0,2}"))throw new IllegalArgumentException("noncanonical IPv4");
            int n=Integer.parseInt(fields[i]);if(n>255)throw new IllegalArgumentException("invalid octet");bytes[i]=(byte)n;
        }
        if(!value.equals("127.0.0.1") && !(bytes[0]==100 && (bytes[1]&255)>=64 && (bytes[1]&255)<=127))
            throw new IllegalArgumentException("not a pilot address");
        return InetAddress.getByAddress(bytes);
    }
    static InetAddress bind(String value)throws SocketException,UnknownHostException {
        var addr=literal(value);
        if(!addr.isLoopbackAddress()){
            var nic=NetworkInterface.getByInetAddress(addr);
            if(nic==null || !nic.getName().equals("tailscale0") || !nic.isUp())throw new IllegalArgumentException("not on local tailscale0");
        }
        return addr;
    }
}
