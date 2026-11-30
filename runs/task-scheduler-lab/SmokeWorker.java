import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.net.ssl.*;

/** One-shot disposable fixture, not a general task executor. Arguments: port, client.p12, trust.p12. */
public class SmokeWorker {
    static KeyStore store(String path,char[] password)throws Exception {
        var ks=KeyStore.getInstance("PKCS12");try(var f=new FileInputStream(path)){ks.load(f,password);}return ks;
    }
    static String ask(SSLContext tls,String host,int port,String key,String message)throws Exception {
        try(var tcp=new Socket()){
            tcp.connect(new InetSocketAddress(host,port),3000);
            try(var s=(SSLSocket)tls.getSocketFactory().createSocket(tcp,host,port,true)){
            s.setSoTimeout(5000);
            var params=s.getSSLParameters();params.setEndpointIdentificationAlgorithm("HTTPS");s.setSSLParameters(params);
            s.startHandshake();s.getOutputStream().write((key+" "+message+"\n").getBytes(StandardCharsets.US_ASCII));
            return new String(s.getInputStream().readNBytes(513),StandardCharsets.US_ASCII).strip();
            }
        }
    }
    public static void main(String[] args)throws Exception {
        var password=System.getenv("LAB_STORE_PASS").toCharArray();String key=System.getenv("LAB_KEY_DEV_PEER");
        var km=KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());km.init(store(args[1],password),password);
        var tm=TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());tm.init(store(args[2],password));
        var tls=SSLContext.getInstance("TLSv1.3");tls.init(km.getKeyManagers(),tm.getTrustManagers(),null);
        if(args.length!=3 && args.length!=4)throw new IllegalArgumentException("expected port, stores, [pilot IPv4]");
        int port=Integer.parseInt(args[0]);String host="localhost";
        if(args.length==4){host=PilotEndpoint.literal(args[3]).getHostAddress();if(port!=PilotEndpoint.PORT)throw new IllegalArgumentException("wrong pilot port");}
        var lease=ask(tls,host,port,key,"claim").split(" ");
        if(lease.length!=4 || !lease[0].equals("dev:runtime-smoke") || !lease[2].equals("worker-dev-peer"))throw new IOException("unexpected fixture claim");
        if(!ask(tls,host,port,key,"done "+lease[0]+" "+lease[1]+" "+lease[3]).equals("OK"))throw new IOException("completion unconfirmed; do not retry blindly");
        System.out.println("PASS packaged worker completed synthetic task");
    }
}
