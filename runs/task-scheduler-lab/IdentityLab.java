import java.sql.SQLException;
import java.util.*;

/** Separate loopback-only experiment entry: no unauthenticated fallback. */
public class IdentityLab {
    enum Role { CONTROL, DEV, VERIFY, READER }
    private record Principal(Role role,String name) {}
    private static final Map<String,Principal> keys = new HashMap<>();
    private static final String ID="(dev|verify):[A-Za-z0-9_-]{1,64}";

    static String dispatch(String line) throws SQLException {
        if(line==null || line.length()>512)return "DENIED";
        String[] a=line.split(" ",-1);
        if(a.length<2)return "DENIED";
        Principal principal=keys.get(a[0]);
        if(principal==null)return "DENIED";
        Role role=principal.role();
        if(role==Role.CONTROL){
            if(a.length==3 && a[1].equals("add") && a[2].matches(ID))return Lab.request("add "+a[2]);
            if(a.length==2 && a[1].equals("publish"))return Lab.request("publish");
        } else if(role==Role.READER){
            if((a.length==3 || (a.length==4 && a[3].matches("[0-9]{1,18}"))) && a[1].equals("history") && a[2].matches(ID))
                return Lab.history(a[2],a.length==4?Long.parseLong(a[3]):0);
        } else {
            String kind=role.name().toLowerCase(Locale.ROOT), owner=principal.name();
            if(a.length==2 && a[1].equals("claim"))return Lab.request("claim "+owner,kind+":*");
            if(a.length==5 && Set.of("begininfer","done","renew","fail","release").contains(a[1]) && a[2].matches(ID)
                    && a[2].startsWith(kind+":") && a[3].matches("[1-9][0-9]{0,8}") && a[4].matches("[0-9a-f-]{36}"))
                return Lab.request(String.join(" ",a[1],a[2],a[3],owner,a[4]));
        }
        return "DENIED";
    }
    private static void register(String variable,Role role,String name){
        String secret=System.getenv(variable);
        if(secret==null || !secret.matches("[a-f0-9]{64}") || keys.putIfAbsent(secret,new Principal(role,name))!=null)
            throw new IllegalArgumentException("Missing, invalid or duplicate identity credential");
    }
    public static void main(String[] args)throws Exception{
        for(Role role:Role.values())register("LAB_KEY_"+role,role,"worker-"+role.name().toLowerCase(Locale.ROOT));
        if(System.getenv("LAB_KEY_DEV_PEER")!=null)register("LAB_KEY_DEV_PEER",Role.DEV,"worker-dev-peer");
        Lab.handler=IdentityLab::dispatch;
        Lab.main(args);
    }
}
