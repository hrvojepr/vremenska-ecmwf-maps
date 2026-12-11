package hr.vremenska.app;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;

/** Downloads a complete forecast before replacing the cached version. */
public final class EcmwfMapUpdater {
    public interface Listener { void onUpdated(boolean updated, String message); }
    private static final String BASE = "https://hrvojepr.github.io/vremenska-ecmwf-maps/";
    private final Context context;
    private final Handler main = new Handler(Looper.getMainLooper());
    public EcmwfMapUpdater(Context context) { this.context=context.getApplicationContext(); }
    public File currentDirectory() { return new File(context.getFilesDir(),"ecmwf_online/current"); }
    private byte[] download(String path) throws Exception {
        HttpURLConnection c=(HttpURLConnection)new URL(BASE+path).openConnection();
        c.setConnectTimeout(12000);c.setReadTimeout(20000);
        c.setUseCaches(false);
        try {
            if(c.getResponseCode()!=200)throw new Exception("HTTP "+c.getResponseCode());
            try(InputStream in=c.getInputStream();java.io.ByteArrayOutputStream out=new java.io.ByteArrayOutputStream()) {
                byte[] buf=new byte[16384];int n;
                while((n=in.read(buf))!=-1)out.write(buf,0,n);
                return out.toByteArray();
            }
        } finally {c.disconnect();}
    }
    private static void delete(File f){
        if(f.isDirectory()){File[] files=f.listFiles();if(files!=null)for(File x:files)delete(x);}
        if(!f.delete()&&f.exists())throw new IllegalStateException("Cannot delete "+f);
    }
    private static void write(File f,byte[] bytes)throws Exception{
        try(FileOutputStream o=new FileOutputStream(f)){o.write(bytes);o.getFD().sync();}
    }
    public void checkAsync(Listener listener){
        new Thread(()->{
            boolean changed=false;String message="";
            try{
                byte[] manifestBytes=download("manifest.json?ts="+System.currentTimeMillis());
                JSONObject manifest=new JSONObject(new String(manifestBytes,StandardCharsets.UTF_8));
                JSONArray frames=manifest.getJSONArray("frames");
                if(frames.length()!=85)throw new Exception("Nepotpuna prognoza");
                String cycle=manifest.getString("cycle_utc");
                File current=currentDirectory();
                File oldManifest=new File(current,"manifest.json");
                if(oldManifest.isFile()){
                    byte[] old=new byte[(int)oldManifest.length()];
                    try(FileInputStream in=new FileInputStream(oldManifest)){
                        if(in.read(old)!=old.length)throw new Exception("Cache read failed");
                    }
                    String previous=new JSONObject(new String(old,StandardCharsets.UTF_8)).optString("cycle_utc","");
                    if(previous.equals(cycle)){message="Prognoza je aktualna";post(listener,false,message);return;}
                }
                File root=new File(context.getFilesDir(),"ecmwf_online");
                if(!root.exists()&&!root.mkdirs())throw new Exception("Cache directory failed");
                File staging=new File(root,"staging");
                if(staging.exists())delete(staging);
                if(!staging.mkdirs())throw new Exception("Staging failed");
                try{
                    Set<String> names=new HashSet<>();
                    for(int i=0;i<frames.length();i++){
                        JSONObject item=frames.getJSONObject(i);
                        String name=item.getString("image");
                        if(!name.matches("europe_t2m_[0-9]{3}\\.webp")||!names.add(name))throw new Exception("Invalid image name");
                        byte[] image=download(name);
                        if(image.length<5000)throw new Exception("Incomplete image: "+name);
                        write(new File(staging,name),image);
                    }
                    write(new File(staging,"manifest.json"),manifestBytes);
                    File backup=new File(root,"previous");
                    if(backup.exists())delete(backup);
                    if(current.exists()&&!current.renameTo(backup))throw new Exception("Backup failed");
                    if(!staging.renameTo(current)){
                        if(backup.exists())backup.renameTo(current);
                        throw new Exception("Publish failed");
                    }
                    changed=true;message="Nova ECMWF prognoza: "+cycle;
                }finally{if(staging.exists())delete(staging);}
            }catch(Exception e){message="Zadrzana prethodna prognoza: "+e.getMessage();}
            post(listener,changed,message);
        },"ECMWF-map-update").start();
    }
    private void post(Listener listener,boolean updated,String message){
        main.post(()->listener.onUpdated(updated,message));
    }
}
