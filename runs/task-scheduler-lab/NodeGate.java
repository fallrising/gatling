import javax.net.ssl.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import java.util.concurrent.*;

/** Loopback pilot gate. Peer identity comes from TLS, never a client field. */
public class NodeGate {
    private record Binding(String certHash,String credential) {}
    private static Binding binding(String suffix){
        var pin=System.getenv("LAB_PIN_"+suffix); var key=System.getenv("LAB_KEY_"+suffix);
        if(pin==null || key==null || !pin.matches("[0-9a-f]{64}") || !key.matches("[0-9a-f]{64}"))
            throw new IllegalArgumentException("Invalid pilot binding");
        return new Binding(pin,key);
    }
    private static KeyStore store(String path,char[] pass)throws Exception{
        var ks=KeyStore.getInstance("PKCS12");try(var in=new FileInputStream(path)){ks.load(in,pass);}return ks;
    }
    // Pilot has exactly two workers. This bounds active handlers, not the OS backlog.
    static final int MAX_ACTIVE=2;
    static final int ADMISSION_MS=5000;
    private static void handle(SSLSocket client,int port,Map<String,String> keys,long deadline){
        try(client){
            client.setSoTimeout(ADMISSION_MS);client.startHandshake();
            byte[] cert=client.getSession().getPeerCertificates()[0].getEncoded();
            String key=keys.get(HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(cert)));
            var in=client.getInputStream();var out=client.getOutputStream();
            var buf=new ByteArrayOutputStream();int ch=-1;
            while(buf.size()<513){
                long remaining=deadline-System.nanoTime();
                if(remaining<=0)return;
                client.setSoTimeout((int)Math.max(1,TimeUnit.NANOSECONDS.toMillis(remaining)));
                ch=in.read();if(ch<32 || ch>=127)break;
                buf.write(ch);
            }
            if(System.nanoTime()-deadline>=0)return;
            // Require exactly one terminated ASCII command; never log request bytes.
            String[] fields=buf.toString(StandardCharsets.US_ASCII).split(" ",-1);
            if(ch!='\n' || buf.size()>512 || key==null || fields.length<2 || !MessageDigest.isEqual(key.getBytes(StandardCharsets.US_ASCII),fields[0].getBytes(StandardCharsets.US_ASCII)) ||
               !Set.of("claim","begininfer","done","renew","release","fail").contains(fields[1])){
                out.write("DENIED\n".getBytes(StandardCharsets.US_ASCII));return;
            }
            try(var backend=new Socket()){
                backend.connect(new InetSocketAddress("127.0.0.1",port),2000);backend.setSoTimeout(5000);
                buf.writeTo(backend.getOutputStream());backend.getOutputStream().write('\n');
                out.write(backend.getInputStream().readNBytes(513));
            }
        }catch(Exception ignored){/* Fail closed; bearer values are not diagnostics. */}
    }
    public static void main(String[] args)throws Exception{
        int backend=Integer.parseInt(args[0]);var a=binding("DEV");var b=binding("DEV_PEER");
        var keys=Map.of(a.certHash,a.credential,b.certHash,b.credential);
        if(a.credential.equals(b.credential))throw new IllegalArgumentException("Duplicate worker key");
        char[] pass=System.getenv("LAB_STORE_PASS").toCharArray();
        var km=KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());km.init(store(args[1],pass),pass);
        var tm=TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());tm.init(store(args[2],pass));
        var tls=SSLContext.getInstance("TLSv1.3");tls.init(km.getKeyManagers(),tm.getTrustManagers(),null);
        if(args.length!=3 && args.length!=4)throw new IllegalArgumentException("expected backend port, stores, [pilot IPv4]");
        var bind=PilotEndpoint.bind(args.length==4?args[3]:"127.0.0.1");
        try(var server=(SSLServerSocket)tls.getServerSocketFactory().createServerSocket(args.length==4?PilotEndpoint.PORT:0,32,bind)){
            server.setNeedClientAuth(true);System.out.println(server.getLocalPort());System.out.flush();
            var slots=new Semaphore(MAX_ACTIVE);
            var timer=new ScheduledThreadPoolExecutor(1);
            timer.setRemoveOnCancelPolicy(true);
            while(true){
                var c=(SSLSocket)server.accept();
                if(!slots.tryAcquire()){c.close();continue;}
                long deadline=System.nanoTime()+TimeUnit.MILLISECONDS.toNanos(ADMISSION_MS);
                Thread.startVirtualThread(()->{
                    // Interruptible virtual-thread socket I/O: bound the whole handler as well.
                    var alarm=timer.schedule(Thread.currentThread()::interrupt,ADMISSION_MS+7000,TimeUnit.MILLISECONDS);
                    try{handle(c,backend,keys,deadline);}finally{alarm.cancel(false);slots.release();}
                });
            }
        }
    }
}
