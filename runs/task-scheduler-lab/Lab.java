import java.io.*;
import java.net.*;
import java.sql.*;
import java.util.*;

/** Local fixture only. One request per socket; one transaction per request. */
public class Lab {
    static String db; static int ttl;
    // In-process observer for the fault harness; never selected by socket requests.
    static java.util.function.Consumer<String> checkpoint = ignored -> {}; 
    static int update(Connection c,String sql,Object... args) throws SQLException {
        try(var p=c.prepareStatement(sql)){for(int i=0;i<args.length;i++)p.setObject(i+1,args[i]);return p.executeUpdate();}
    }
    // Snapshot an intent, perform the external effect without a jobs DB transaction,
    // then acknowledge conditionally. Concurrent senders share one sink key.
    static String publish(boolean drop) throws SQLException {
        String id;
        try(var c=DriverManager.getConnection(db);var s=c.createStatement();var rows=s.executeQuery("select id from outbox order by id limit 1")){
            if(!rows.next())return "EMPTY";
            id=rows.getString(1);
        }
        checkpoint.accept("before-sink");
        boolean consistent;
        try(var sink=DriverManager.getConnection(db+".sink");var init=sink.createStatement()){
            init.execute("create table if not exists receipts(id text primary key)");
            init.execute("create table if not exists evidence(id text primary key, result text not null)");
            init.execute("begin immediate");
            int fresh=update(sink,"insert or ignore into receipts values(?)",id);
            if(fresh==1)update(sink,"insert into evidence values(?,?)",id,"PASS:"+id);
            try(var q=sink.prepareStatement("select result from evidence where id=?")){
                q.setString(1,id);try(var row=q.executeQuery()){consistent=row.next() && ("PASS:"+id).equals(row.getString(1));}
            }
            init.execute("commit");
        }
        if(drop)return "UNKNOWN";
        try(var c=DriverManager.getConnection(db)){
            c.setAutoCommit(false);
            update(c,"update jobs set state=? where id=? and state='publishing'",consistent?"succeeded":"quarantine",id);
            update(c,"delete from outbox where id=?",id);c.commit();
        }
        return consistent?"OK":"CONFLICT";
    }
    // Single SELECT snapshot, max 50 events after cursor; output excludes the token.
    static String history(String id,long after) throws SQLException {
        try(var c=DriverManager.getConnection(db);var p=c.prepareStatement("select j.state,h.seq,h.gen,h.owner,h.event from jobs j left join history h on h.id=j.id and h.seq>? where j.id=? order by h.seq limit 50")){
            p.setLong(1,after);p.setString(2,id);
            try(var r=p.executeQuery()){
                if(!r.next())return "NOT_FOUND";
                var result=new StringBuilder(r.getString(1));
                do {if(r.getObject(2)!=null)result.append(" ").append(r.getLong(2)).append(':').append(r.getLong(3)).append(':').append(r.getString(4)).append(':').append(r.getString(5));} while(r.next());
                return result.toString();
            }
        }
    }
    interface Handler { String handle(String line) throws SQLException; }
    static Handler handler = Lab::request;
    static String request(String line) throws SQLException { return request(line,"*"); }
    static String request(String line,String scope) throws SQLException {
        String[] a=line.split(" ");
        if(a[0].equals("history"))return history(a[1],a.length==3?Long.parseLong(a[2]):0);
        if(a[0].equals("publish") || a[0].equals("dropReply"))return publish(a[0].equals("dropReply"));
        try(var c=DriverManager.getConnection(db); var s=c.createStatement()){
            s.execute("pragma busy_timeout=150");
            s.execute("begin immediate"); // close without commit rolls back
            long now=System.currentTimeMillis(); String r="OK";
            String retry="state=case when exists(select 1 from inference where inference.id=jobs.id) then 'quarantine' when gen>=3 then 'dead' else 'wait' end, due=?+1000*gen, token=null";
            switch(a[0]){
            case "add" -> update(c,"insert or ignore into jobs(id,state) values(?,'ready')",a[1]);
            case "claim" -> {
                update(c,"insert into history(id,gen,owner,event) select id,gen,owner,'lease-expired' from jobs where state='running' and due<=? and id glob ?",now,scope);
                update(c,"update jobs set "+retry+" where state='running' and due<=? and id glob ?",now,now,scope);
                String token=UUID.randomUUID().toString();
                try(var p=c.prepareStatement("update jobs set state='running',owner=?,token=?,gen=gen+1,due=? where id=(select id from jobs where state in ('wait','ready') and due<=? and id glob ? order by due,id limit 1) returning id,gen")){
                    p.setString(1,a[1]);p.setString(2,token);p.setLong(3,now+ttl);p.setLong(4,now);p.setString(5,scope);
                    try(var rows=p.executeQuery()){r=rows.next()?rows.getString(1)+" "+rows.getInt(2)+" "+a[1]+" "+token:"EMPTY";}
                }
            }
            case "begininfer" -> {
                // Commit the possibly-billable intent before any outbound HTTP call.
                // Never infer non-delivery from an absent response (including our own ACK).
                int fresh=update(c,"insert or ignore into inference(id,generation) select id,gen from jobs where id=? and gen=? and owner=? and token=? and state='running' and due>?",a[1],a[2],a[3],a[4],now);
                if(fresh==0)r="DENIED";
                else update(c,"insert into history(id,gen,owner,event) select id,gen,owner,'inference-reserved' from jobs where id=?",a[1]);
            }
            case "done","renew","fail","release" -> {
                String set=switch(a[0]){case "done" -> "state='publishing',token=null,due=?";case "renew" -> "due=?";default -> retry;};
                int n=update(c,"update jobs set "+set+" where id=? and gen=? and owner=? and token=? and state='running' and due>?",a[0].equals("renew")?now+ttl:now,a[1],a[2],a[3],a[4],now);
                if(n==0){
                    r="STALE";
                    update(c,"insert into history(id,gen,owner,event) select id,?,null,? from jobs where id=?",Long.parseLong(a[2]),"rejected-"+a[0]+"-lease-mismatch-or-expired",a[1]);
                }else if(a[0].equals("done")){
                    checkpoint.accept("before-outbox");
                    update(c,"insert into outbox values(?)",a[1]);
                }else if(a[0].equals("fail") || a[0].equals("release")){
                    update(c,"insert into history(id,gen,owner,event) select id,gen,owner,? from jobs where id=?","worker-"+a[0],a[1]);
                }
            }
            default -> throw new IllegalArgumentException();
            }
            s.execute("commit");
            if(a[0].equals("done") && r.equals("OK"))checkpoint.accept("after-commit");
            return r;
        }
    }
    public static void main(String[] args)throws Exception{
        db="jdbc:sqlite:"+args[0];ttl=Integer.parseInt(args[1]);
        try(var c=DriverManager.getConnection(db);var s=c.createStatement()){
            s.execute("pragma journal_mode=WAL");s.execute("create table if not exists jobs(id text primary key,state text,gen integer default 0,owner text,token text,due integer default 0)");s.execute("create table if not exists outbox(id text primary key)");
        }
        try(var c=DriverManager.getConnection(db);var s=c.createStatement()){
            s.execute("create table if not exists inference(id text primary key,generation integer not null)");
            s.execute("create table if not exists history(seq integer primary key,id text not null,gen integer,owner text,event text not null)");
            s.execute("create index if not exists history_task on history(id,seq)");
            s.execute("create trigger if not exists job_created after insert on jobs begin insert into history(id,gen,event) values(new.id,new.gen,'created'); end");
            s.execute("create trigger if not exists job_changed after update of state on jobs when old.state<>new.state begin insert into history(id,gen,owner,event) values(new.id,new.gen,new.owner,old.state||'->'||new.state); end");
        }
        try(var server=new ServerSocket(0,50,InetAddress.getByName("127.0.0.1"))){
            System.out.println(server.getLocalPort());System.out.flush();
            while(true){var sock=server.accept();Thread.startVirtualThread(()->{try(sock;var in=new BufferedReader(new InputStreamReader(sock.getInputStream()));var out=new PrintWriter(sock.getOutputStream(),true)){try{out.println(handler.handle(in.readLine()));}catch(SQLException e){if(e.getErrorCode()!=5)throw e;out.println("BUSY");}}catch(Exception e){e.printStackTrace();}});}
        }
    }
}
