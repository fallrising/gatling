public class TestPilotEndpoint {
    public static void main(String[] args)throws Exception {
        for(String bad:new String[]{"0.0.0.0","localhost","100.63.255.255","100.128.0.0","100.064.0.1","100.64.0.256","::1"}){
            try{PilotEndpoint.literal(bad);throw new AssertionError("accepted: "+bad);}catch(IllegalArgumentException expected){}
        }
        for(String ok:new String[]{"127.0.0.1","100.64.0.0","100.127.255.255"}){
            if(!PilotEndpoint.literal(ok).getHostAddress().equals(ok))throw new AssertionError();
        }
        System.out.println("PASS pilot endpoint allowlist");
    }
}
