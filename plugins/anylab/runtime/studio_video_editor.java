class Shot {
    final String tab, follow;
    final double[] position, rotation;
    final double duration;
    Shot(String tab,double[] position,double[] rotation,double duration,String follow) {
        this.tab=tab; this.position=position; this.rotation=rotation; this.duration=duration; this.follow=follow;
    }
}
class Cue {
    final String event;
    final Shot shot;
    int before;
    final double delay;
    double triggeredAt=-1;
    boolean done;
    Cue(String event,double delay,Shot shot) { this.event=event; this.delay=delay; this.shot=shot; }
}
class Beat {
    final String title;
    final double duration;
    final Shot shot;
    final Cue[] cues;
    Beat(String title,double duration,Shot shot,Cue[] cues) {
        this.title=title; this.duration=duration; this.shot=shot; this.cues=cues;
    }
}
final Beat[] editedRoute={@BEATS@};
class EditedCamera {
    int index=-1;
    double start=-1, stageStart, shotStart, angle2D;
    String tab="2d";
    Shot shot;
    double[] from, to, published;
    com.anylogic.engine.Agent followed;
    double progress(double now) {
        double u=shot.duration<=0 ? 1 : Math.min(1,(now-shotStart)/shot.duration);
        return u*u*(3-2*u);
    }
    int count(String key) { return @SIGNALS@; }
    com.anylogic.engine.Agent target(String key) { return @TARGET@; }
    void log(java.nio.file.Path file,String value) {
        try {java.nio.file.Files.writeString(file,value,java.nio.file.StandardOpenOption.CREATE,java.nio.file.StandardOpenOption.APPEND);}
        catch(java.io.IOException e) {throw new RuntimeException(e);}
    }
    void apply(Shot next,double now) {
        if (!next.tab.equals("keep")) tab=next.tab;
        if (!tab.equals("2d")) angle2D=0;
        if (tab.equals("2d")) {
            @VIEW2D@.navigateTo();
            from=new double[]{@VIEW2D@.getX(),@VIEW2D@.getY(),0,angle2D,0};
        } else if (tab.equals("3d")) {
            @VIEW3D@.navigateTo();
            from=new double[]{@CAMERA@.getX(),@CAMERA@.getY(),@CAMERA@.getZ(),
                Math.toDegrees(@CAMERA@.getRotationX()),Math.toDegrees(@CAMERA@.getRotationZ())};
        } else {
            anylabBlockDiagram.navigateTo();
            from=new double[5];
        }
        shot=next; shotStart=now; to=from.clone(); followed=null;
        if (next.position!=null && next.position.length==(tab.equals("3d") ? 3 : 2))
            System.arraycopy(next.position,0,to,0,next.position.length);
        if(tab.equals("2d") && next.position!=null) {
            to[0]-=@VIEW2D@.getWidth()/2;
            to[1]-=@VIEW2D@.getHeight()/2;
        }
        if (next.rotation!=null && next.rotation.length==(tab.equals("3d") ? 2 : 1))
            System.arraycopy(next.rotation,0,to,3,next.rotation.length);
        double end=tab.equals("2d") ? angle2D+Math.IEEEremainder(to[3]-angle2D,360) : 0;
        if(tab.equals("2d")) to[3]=end;
        log(java.nio.file.Path.of(@ROTATION@),(now-start)+","+Math.toRadians(angle2D)+","+
            Math.toRadians(end)+","+(tab.equals("2d") ? next.duration : 0)+"\n");
        published=from.clone();
    }
    boolean tick() {
        double now=System.nanoTime()/1e9;
        if(start<0) {
            if(!java.nio.file.Files.exists(java.nio.file.Path.of(@MARKER@))) return true;
            start=now;
            getEngine().setRealTimeScale(@SPEED@);
        }
        if(shot!=null && tab.equals("2d")) angle2D=from[3]+(to[3]-from[3])*progress(now);
        if(index<0 || now-stageStart>=editedRoute[index].duration) {
            if(++index>=editedRoute.length) {
                log(java.nio.file.Path.of(@FINISH@),"done");
                return false;
            }
            stageStart=now;
            Beat step=editedRoute[index];
            log(java.nio.file.Path.of(@TRACE@),index+","+(now-start)+"\n");
            apply(step.shot,now);
            for(Cue cue:step.cues) cue.before=count(cue.event);
        }
        for(Cue cue:editedRoute[index].cues) {
            if(cue.triggeredAt<0 && count(cue.event)>cue.before) cue.triggeredAt=now;
            if(!cue.done && cue.triggeredAt>=0 && now-cue.triggeredAt>=cue.delay) {
                cue.done=true;
                log(java.nio.file.Path.of(@CUES@),index+","+cue.event+","+(now-start)+"\n");
                apply(cue.shot,now);
            }
        }
        if(tab.equals("logic")) return true;
        if(followed==null && !shot.follow.isEmpty()) {
            followed=target(shot.follow);
            if(followed==null) return true;
            if(tab.equals("3d")) shotStart=now;
        }
        com.anylogic.engine.Agent focus=followed;
        if(focus==null && shot.position==null && shot.rotation==null) return true;
        double u=progress(now);
        double[] v=to.clone();
        if(focus!=null) {
            boolean three=tab.equals("3d");
            double[] offset=shot.position!=null && shot.position.length==(three ? 3 : 2) ? shot.position : null;
            v[0]=focus.getX()+(offset!=null ? offset[0] : three ? 64 : 0);
            v[1]=focus.getY()+(offset!=null ? offset[1] : three ? 76 : 0);
            if(three) {
                v[2]=focus.getZ()+(offset!=null && offset.length==3 ? offset[2] : 40);
                if(shot.rotation==null) {
                    double dx=focus.getX()-v[0], dy=focus.getY()-v[1];
                    v[3]=Math.toDegrees(Math.atan2(v[2]-focus.getZ()-8,Math.hypot(dx,dy)));
                    v[4]=Math.toDegrees(Math.atan2(dy,dx));
                }
            } else {
                v[0]-=@VIEW2D@.getWidth()/2;
                v[1]-=@VIEW2D@.getHeight()/2;
            }
        }
        for(int k=0;k<5;k++) {
            double delta=v[k]-from[k];
            if(k>=3) delta=Math.IEEEremainder(delta,360);
            v[k]=from[k]+delta*u;
        }
        if(tab.equals("2d")) angle2D=v[3];
        if(java.util.Arrays.equals(published,v)) return true;
        published=v;
        if(tab.equals("3d")) {
            @CAMERA@.setPos(v[0],v[1],v[2]);
            @CAMERA@.setRotationX(Math.toRadians(v[3]));
            @CAMERA@.setRotationZ(Math.toRadians(v[4]));
            @CAMERA@.update();
        } else {
            @VIEW2D@.setX(v[0]); @VIEW2D@.setY(v[1]);
            if(focus!=null || shot.position!=null) @VIEW2D@.navigateTo();
        }
        return true;
    }
}
@VIEW2D@.navigateTo();
final EditedCamera editedCamera=new EditedCamera();
class EditedCameraTick extends com.anylogic.engine.DynamicEvent {
    EditedCameraTick(){super(Main.this,@CADENCE@);}
    @Override public void execute(){if(editedCamera.tick())new EditedCameraTick();}
}
new EditedCameraTick();
