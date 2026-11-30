import java.io.*;
import java.net.*;
import java.sql.*;
import java.util.*;

/** Local fixture only. One request per socket; one transaction per request. */
public class Lab {
    static String db; static int ttl;
    static int update(Connection c,String sql,Object... args) throws SQLException {
        try(var p=c.prepareStatement(sql)){for(int i=0;i<args.length;i++)p.setObject(i+1,args[i]);return p.executeUpdate();}
    }
    static String request(String line) throws SQLException {
        String[] a=line.split(" ");
        try(var c=DriverManager.getConnection(db); var s=c.createStatement()){
            s.execute("begin immediate"); // close without commit rolls back
            long now=System.currentTimeMillis(); String r="OK";
            String retry="state=case when gen>=3 then 'dead' else 'wait' end, due=?+1000*gen, token=null";
            switch(a[0]){
            case "add" -> update(c,"insert or ignore into jobs(id,state) values(?,'ready')",a[1]);
            case "claim" -> {
                update(c,"update jobs set "+retry+" where state='running' and due<=?",now,now);
                String token=UUID.randomUUID().toString();
                try(var p=c.prepareStatement("update jobs set state='running',owner=?,token=?,gen=gen+1,due=? where id=(select id from jobs where state in ('wait','ready') and due<=? order by due,id limit 1) returning id,gen")){
                    p.setString(1,a[1]);p.setString(2,token);p.setLong(3,now+ttl);p.setLong(4,now);
                    try(var rows=p.executeQuery()){r=rows.next()?rows.getString(1)+" "+rows.getInt(2)+" "+a[1]+" "+token:"EMPTY";}
                }
            }
            case "done","renew","fail","release" -> {
                String set=switch(a[0]){case "done" -> "state='publishing',token=null,due=?";case "renew" -> "due=?";default -> retry;};
                int n=update(c,"update jobs set "+set+" where id=? and gen=? and owner=? and token=? and state='running' and due>?",a[0].equals("renew")?now+ttl:now,a[1],a[2],a[3],a[4],now);
                if(n==0)r="STALE";else if(a[0].equals("done"))update(c,"insert into outbox values(?)",a[1]);
            }
            case "publish","dropReply" -> {
                // Independent durable sink: the remote commit survives a local rollback.
                try(var pending=s.executeQuery("select id from outbox order by id limit 1")){
                    if(!pending.next()){r="EMPTY";break;}
                    String id=pending.getString(1);pending.close();
                    try(var sink=DriverManager.getConnection(db+".sink");var init=sink.createStatement()){
                        init.execute("create table if not exists receipts(id text primary key)");
                        try(var read=sink.prepareStatement("select id from receipts where id=?")){
                            read.setString(1,id);try(var found=read.executeQuery()){if(!found.next())update(sink,"insert into receipts values(?)",id);}
                        }
                    }
                    if(a[0].equals("dropReply")){s.execute("rollback");return "UNKNOWN";}
                    update(c,"update jobs set state='succeeded' where id=? and state='publishing'",id);update(c,"delete from outbox where id=?",id);
                }
            }
            default -> throw new IllegalArgumentException();
            }
            s.execute("commit");return r;
        }
    }
    public static void main(String[] args)throws Exception{
        db="jdbc:sqlite:"+args[0];ttl=Integer.parseInt(args[1]);
        try(var c=DriverManager.getConnection(db);var s=c.createStatement()){
            s.execute("pragma journal_mode=WAL");s.execute("create table if not exists jobs(id text primary key,state text,gen integer default 0,owner text,token text,due integer default 0)");s.execute("create table if not exists outbox(id text primary key)");
        }
        try(var server=new ServerSocket(0,50,InetAddress.getByName("127.0.0.1"))){
            System.out.println(server.getLocalPort());System.out.flush();
            while(true){var sock=server.accept();Thread.startVirtualThread(()->{try(sock;var in=new BufferedReader(new InputStreamReader(sock.getInputStream()));var out=new PrintWriter(sock.getOutputStream(),true)){out.println(request(in.readLine()));}catch(Exception e){e.printStackTrace();}});}
        }
    }
}
