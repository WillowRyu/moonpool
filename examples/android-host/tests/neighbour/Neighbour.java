package com.example.neighbour;

import android.app.Activity;
import android.os.Bundle;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Another app on the device. It shows what it was given, letter by letter as it came, and has a field for the name of a user. */
public class Neighbour extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout screen = new LinearLayout(this);
        screen.setOrientation(LinearLayout.VERTICAL);
        screen.setPadding(50, 300, 50, 50);
        TextView given = new TextView(this);
        Bundle more = getIntent().getExtras();
        given.setText(getPackageName() + " got " + getIntent().getDataString() + " and " + (more == null ? "nothing else" : more.keySet()));
        screen.addView(given);
        EditText user = new EditText(this);
        user.setHint("User");
        user.setAutofillHints(View.AUTOFILL_HINT_USERNAME);
        screen.addView(user);
        setContentView(screen);
    }
}
